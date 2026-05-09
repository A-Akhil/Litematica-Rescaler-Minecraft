from __future__ import annotations

import gzip
import io
import math
import tempfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import nbtlib


@dataclass
class RescaleRequest:
	dimension: str
	target_size: Optional[int]
	scale_factor: Optional[float]
	min_limit: Optional[int]


def _required_bits(palette_size: int) -> int:
	if palette_size <= 1:
		return 2
	return max(2, math.ceil(math.log2(palette_size)))


def _index_from_xyz(x: int, y: int, z: int, size_x: int, size_y: int, size_z: int) -> int:
	return (y * size_x * size_z) + (z * size_x) + x


def _get_long_array_value(data: List[int], bits: int, index: int) -> int:
	bit_index = index * bits
	long_index = bit_index >> 6
	start_offset = bit_index & 63
	if long_index >= len(data):
		return 0
	current = data[long_index] & ((1 << 64) - 1)
	if start_offset + bits <= 64:
		mask = (1 << bits) - 1
		return (current >> start_offset) & mask

	part = 64 - start_offset
	low_mask = (1 << part) - 1
	low = (current >> start_offset) & low_mask
	high_bits = bits - part
	if long_index + 1 >= len(data):
		return low
	high_mask = (1 << high_bits) - 1
	high = (data[long_index + 1] & ((1 << 64) - 1)) & high_mask
	return (high << part) | low


def _set_long_array_value(data: List[int], bits: int, index: int, value: int) -> None:
	bit_index = index * bits
	long_index = bit_index >> 6
	start_offset = bit_index & 63
	mask = (1 << bits) - 1
	value &= mask

	if start_offset + bits <= 64:
		clear_mask = ~(mask << start_offset)
		data[long_index] = (data[long_index] & clear_mask) | (value << start_offset)
		return

	part = 64 - start_offset
	low_mask = (1 << part) - 1
	high_bits = bits - part
	high_mask = (1 << high_bits) - 1

	low_value = value & low_mask
	high_value = (value >> part) & high_mask

	clear_low = ~(low_mask << start_offset)
	data[long_index] = (data[long_index] & clear_low) | (low_value << start_offset)
	data[long_index + 1] = (data[long_index + 1] & ~high_mask) | high_value


def _to_signed_64(value: int) -> int:
	if value >= (1 << 63):
		return value - (1 << 64)
	return value


def _apply_min_limit(target: int, original: int, dimension: str, min_limit: Optional[int]) -> Tuple[int, int]:
	hard_min = min_limit if min_limit is not None else max(1, math.ceil(original * 0.1))
	if target < hard_min:
		raise ValueError(f"target_size {target} is below the absolute minimum limit {hard_min} for dimension {dimension}.")
	return target, hard_min


def _scale_position(value: int, scale: float) -> int:
	return int(math.floor(value * scale))


def _set_tag_value(container, key: str, value: int) -> None:
	if key in container:
		tag_type = type(container[key])
		container[key] = tag_type(value)


def _set_list_value(lst, index: int, value: float) -> None:
	if index < len(lst):
		tag_type = type(lst[index])
		lst[index] = tag_type(value)


def get_litematic_info(content: bytes) -> Dict[str, Any]:
	nbt = _load_litematic(content)
	metadata = nbt["Metadata"]
	size = metadata["EnclosingSize"]
	size_x = int(size["x"])
	size_y = int(size["y"])
	size_z = int(size["z"])
	
	total_volume = int(metadata.get("TotalVolume", size_x * size_y * size_z))
	total_blocks = int(metadata.get("TotalBlocks", total_volume // 2))
	
	density = total_blocks / max(1, total_volume)
	
	palette_size = 0
	if "Regions" in nbt:
		for region in nbt["Regions"].values():
			if "BlockStatePalette" in region:
				palette_size = max(palette_size, len(region["BlockStatePalette"]))
				
	density_factor = max(0.0, min(100.0, (1.0 - density) * 100.0))
	palette_factor = min(50, palette_size)
	complexity_score = min(100, int(density_factor * 0.7 + palette_factor * 0.3))
	
	abs_scale = 0.1
	abs_min_x = max(1, math.ceil(size_x * abs_scale))
	abs_min_y = max(1, math.ceil(size_y * abs_scale))
	abs_min_z = max(1, math.ceil(size_z * abs_scale))
	
	rec_scale = 0.2 + (complexity_score / 100.0) * 0.2
	rec_min_x = max(abs_min_x, math.ceil(size_x * rec_scale))
	rec_min_y = max(abs_min_y, math.ceil(size_y * rec_scale))
	rec_min_z = max(abs_min_z, math.ceil(size_z * rec_scale))
	
	proj, proj_w, proj_h = _get_original_projection(nbt)
	
	return {
		"x": size_x,
		"y": size_y,
		"z": size_z,
		"volume": total_volume,
		"total_blocks": total_blocks,
		"density": density,
		"complexity_score": complexity_score,
		"abs_min": {"x": abs_min_x, "y": abs_min_y, "z": abs_min_z},
		"rec_min": {"x": rec_min_x, "y": rec_min_y, "z": rec_min_z},
		"projection": proj,
		"proj_w": proj_w,
		"proj_h": proj_h
	}

def _get_original_projection(nbt) -> Tuple[List[int], int, int]:
	if "Regions" not in nbt or len(nbt["Regions"]) == 0:
		return [], 0, 0
	region = list(nbt["Regions"].values())[0]
	size_x = int(region["Size"]["x"])
	size_y = int(region["Size"]["y"])
	size_z = int(region["Size"]["z"])
	palette = region["BlockStatePalette"]
	bits = _required_bits(len(palette))
	src_states = [value & ((1 << 64) - 1) for value in list(region["BlockStates"])]
	air_index = _find_air_index(palette)
	
	proj = [0] * (size_x * size_y)
	total = size_x * size_y * size_z
	for idx in range(total):
		val = _get_long_array_value(src_states, bits, idx)
		if air_index is None or val != air_index:
			y = idx // (size_x * size_z)
			x = idx % size_x
			proj[y * size_x + x] = 1
	return proj, size_x, size_y

def get_litematic_preview(content: bytes, request: RescaleRequest) -> Dict[str, Any]:
	nbt = _load_litematic(content)
	if "Regions" not in nbt:
		raise ValueError("Invalid litematic: missing Regions")
	dimension = request.dimension.lower()
	region = list(nbt["Regions"].values())[0]
	size_x = int(region["Size"]["x"])
	size_y = int(region["Size"]["y"])
	size_z = int(region["Size"]["z"])
	
	target_dim = {"x": size_x, "y": size_y, "z": size_z}
	original_dim = target_dim[dimension]
	
	if request.target_size is not None:
		target_dim[dimension] = request.target_size
	else:
		scale = request.scale_factor if request.scale_factor is not None else 1.0
		target_dim[dimension] = int(round(original_dim * scale))
		
	new_dim, _ = _apply_min_limit(target_dim[dimension], original_dim, dimension, request.min_limit)
	target_dim[dimension] = new_dim
	
	scale_x = target_dim["x"] / size_x
	scale_y = target_dim["y"] / size_y
	scale_z = target_dim["z"] / size_z
	
	palette = region["BlockStatePalette"]
	bits = _required_bits(len(palette))
	src_states = [value & ((1 << 64) - 1) for value in list(region["BlockStates"])]
	air_index = _find_air_index(palette)
	
	proj = [0] * (target_dim["x"] * target_dim["y"])
	
	for ny in range(target_dim["y"]):
		sy_start = min(size_y - 1, int(ny / scale_y))
		sy_end = min(size_y - 1, int((ny + 1) / scale_y) - 1) if scale_y < 1.0 else sy_start
		for nz in range(target_dim["z"]):
			sz_start = min(size_z - 1, int(nz / scale_z))
			sz_end = min(size_z - 1, int((nz + 1) / scale_z) - 1) if scale_z < 1.0 else sz_start
			for nx in range(target_dim["x"]):
				sx_start = min(size_x - 1, int(nx / scale_x))
				sx_end = min(size_x - 1, int((nx + 1) / scale_x) - 1) if scale_x < 1.0 else sx_start
				
				solid = False
				for sy in range(sy_start, sy_end + 1):
					for sz in range(sz_start, sz_end + 1):
						for sx in range(sx_start, sx_end + 1):
							src_index = _index_from_xyz(sx, sy, sz, size_x, size_y, size_z)
							value = _get_long_array_value(src_states, bits, src_index)
							if air_index is None or value != air_index:
								solid = True
								break
						if solid: break
					if solid: break
				
				if solid:
					proj[ny * target_dim["x"] + nx] = 1
					
	return {"projection": proj, "proj_w": target_dim["x"], "proj_h": target_dim["y"]}


def rescale_litematic(content: bytes, request: RescaleRequest) -> bytes:
	nbt = _load_litematic(content)
	if "Regions" not in nbt:
		raise ValueError("Invalid litematic: missing Regions")

	dimension = request.dimension.lower()
	if dimension not in {"x", "y", "z"}:
		raise ValueError("dimension must be one of x, y, z")

	regions = nbt["Regions"]
	total_volume = 0
	total_blocks = 0
	air_index_cache: Dict[str, Optional[int]] = {}

	for region_name in regions.keys():
		region = regions[region_name]
		size = region["Size"]
		size_x = int(size["x"])
		size_y = int(size["y"])
		size_z = int(size["z"])

		target_dim = {
			"x": size_x,
			"y": size_y,
			"z": size_z,
		}

		original_dim = {"x": size_x, "y": size_y, "z": size_z}[dimension]

		if request.target_size is not None:
			if request.target_size <= 0:
				raise ValueError("target_size must be > 0")
			target_dim[dimension] = request.target_size
		else:
			scale = request.scale_factor if request.scale_factor is not None else 1.0
			if scale <= 0:
				raise ValueError("scale_factor must be > 0")
			target_dim[dimension] = int(round(original_dim * scale))

		new_dim, minimum = _apply_min_limit(
			target_dim[dimension],
			original_dim,
			dimension,
			request.min_limit,
		)
		target_dim[dimension] = new_dim

		scale_x = target_dim["x"] / size_x
		scale_y = target_dim["y"] / size_y
		scale_z = target_dim["z"] / size_z

		palette = region["BlockStatePalette"]
		palette_size = len(palette)
		bits = _required_bits(palette_size)
		src_states = [value & ((1 << 64) - 1) for value in list(region["BlockStates"])]

		new_volume = target_dim["x"] * target_dim["y"] * target_dim["z"]
		new_long_count = math.ceil((new_volume * bits) / 64)
		new_states = [0 for _ in range(new_long_count)]

		air_index = air_index_cache.get(region_name)
		if air_index is None:
			air_index = _find_air_index(palette)
			air_index_cache[region_name] = air_index

		for ny in range(target_dim["y"]):
			sy_start = min(size_y - 1, int(ny / scale_y))
			sy_end = min(size_y - 1, int((ny + 1) / scale_y) - 1) if scale_y < 1.0 else sy_start
			for nz in range(target_dim["z"]):
				sz_start = min(size_z - 1, int(nz / scale_z))
				sz_end = min(size_z - 1, int((nz + 1) / scale_z) - 1) if scale_z < 1.0 else sz_start
				for nx in range(target_dim["x"]):
					sx_start = min(size_x - 1, int(nx / scale_x))
					sx_end = min(size_x - 1, int((nx + 1) / scale_x) - 1) if scale_x < 1.0 else sx_start
					
					best_value = None
					fallback_value = None
					for sy in range(sy_start, sy_end + 1):
						for sz in range(sz_start, sz_end + 1):
							for sx in range(sx_start, sx_end + 1):
								src_index = _index_from_xyz(sx, sy, sz, size_x, size_y, size_z)
								value = _get_long_array_value(src_states, bits, src_index)
								if fallback_value is None:
									fallback_value = value
								if air_index is not None and value != air_index:
									best_value = value
									break
							if best_value is not None: break
						if best_value is not None: break

					final_value = best_value if best_value is not None else (fallback_value if fallback_value is not None else 0)
					
					dst_index = _index_from_xyz(nx, ny, nz, target_dim["x"], target_dim["y"], target_dim["z"])
					_set_long_array_value(new_states, bits, dst_index, final_value)
					if air_index is not None and final_value != air_index:
						total_blocks += 1

		total_volume += new_volume

		_set_tag_value(region["Size"], "x", target_dim["x"])
		_set_tag_value(region["Size"], "y", target_dim["y"])
		_set_tag_value(region["Size"], "z", target_dim["z"])

		if "Position" in region:
			pos = region["Position"]
			_set_tag_value(pos, "x", _scale_position(int(pos["x"]), scale_x))
			_set_tag_value(pos, "y", _scale_position(int(pos["y"]), scale_y))
			_set_tag_value(pos, "z", _scale_position(int(pos["z"]), scale_z))

		if "TileEntities" in region:
			for tile in region["TileEntities"]:
				_set_tag_value(tile, "x", _scale_position(int(tile["x"]), scale_x))
				_set_tag_value(tile, "y", _scale_position(int(tile["y"]), scale_y))
				_set_tag_value(tile, "z", _scale_position(int(tile["z"]), scale_z))

		if "Entities" in region:
			for entity in region["Entities"]:
				if "Pos" in entity and len(entity["Pos"]) >= 3:
					_set_list_value(entity["Pos"], 0, float(entity["Pos"][0]) * scale_x)
					_set_list_value(entity["Pos"], 1, float(entity["Pos"][1]) * scale_y)
					_set_list_value(entity["Pos"], 2, float(entity["Pos"][2]) * scale_z)

		region["BlockStates"] = nbtlib.tag.LongArray([_to_signed_64(v) for v in new_states])

	_update_metadata(nbt)
	metadata = nbt["Metadata"]
	_set_tag_value(metadata, "TotalVolume", int(total_volume))
	if total_blocks > 0:
		_set_tag_value(metadata, "TotalBlocks", int(total_blocks))

	return _save_litematic(nbt)


def _find_air_index(palette) -> Optional[int]:
	for idx, entry in enumerate(palette):
		name = entry.get("Name")
		if name == "minecraft:air":
			return idx
	return None


def _update_metadata(nbt: nbtlib.File) -> None:
	regions = nbt["Regions"]
	min_x = min_y = min_z = None
	max_x = max_y = max_z = None
	for region_name in regions.keys():
		region = regions[region_name]
		size = region["Size"]
		pos = region.get("Position", {"x": 0, "y": 0, "z": 0})
		x0 = int(pos["x"])
		y0 = int(pos["y"])
		z0 = int(pos["z"])
		x1 = x0 + int(size["x"])
		y1 = y0 + int(size["y"])
		z1 = z0 + int(size["z"])
		min_x = x0 if min_x is None else min(min_x, x0)
		min_y = y0 if min_y is None else min(min_y, y0)
		min_z = z0 if min_z is None else min(min_z, z0)
		max_x = x1 if max_x is None else max(max_x, x1)
		max_y = y1 if max_y is None else max(max_y, y1)
		max_z = z1 if max_z is None else max(max_z, z1)

	if min_x is None:
		return

	enclosing = nbt["Metadata"]["EnclosingSize"]
	_set_tag_value(enclosing, "x", int(max_x - min_x))
	_set_tag_value(enclosing, "y", int(max_y - min_y))
	_set_tag_value(enclosing, "z", int(max_z - min_z))


def _load_litematic(content: bytes) -> nbtlib.File:
	with gzip.GzipFile(fileobj=io.BytesIO(content), mode="rb") as gz:
		return nbtlib.File.parse(gz)


def _save_litematic(nbt: nbtlib.File) -> bytes:
	with tempfile.NamedTemporaryFile(delete=True) as temp:
		nbt.save(temp.name, gzipped=True)
		temp.seek(0)
		return temp.read()
