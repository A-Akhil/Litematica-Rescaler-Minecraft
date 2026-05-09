from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.core.engine import RescaleRequest, rescale_litematic, get_litematic_info, get_litematic_preview


app = FastAPI(title="Litematica Rescaler")

app.add_middleware(
	CORSMiddleware,
	allow_origins=["*"],
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)


@app.post("/info")
async def info(request: Request, x_filename: Optional[str] = Header(None, alias="X-Filename")):
	if not x_filename or not x_filename.endswith(".litematic"):
		raise HTTPException(status_code=400, detail="X-Filename header with .litematic is required.")
	content = await request.body()
	try:
		data = get_litematic_info(content)
	except Exception as exc:
		raise HTTPException(status_code=400, detail=f"Failed to parse file: {exc}") from exc
	return JSONResponse(content=data)


@app.post("/preview")
async def preview(
	request: Request,
	dimension: str = Query(...),
	target_size: Optional[int] = Query(None),
	scale_factor: Optional[float] = Query(None),
	min_limit: Optional[int] = Query(None),
	x_filename: Optional[str] = Header(None, alias="X-Filename"),
):
	if not x_filename or not x_filename.endswith(".litematic"):
		raise HTTPException(status_code=400, detail="X-Filename header with .litematic is required.")

	if target_size is None and scale_factor is None:
		raise HTTPException(status_code=400, detail="Provide target_size or scale_factor.")

	rescale_request = RescaleRequest(
		dimension=dimension,
		target_size=target_size,
		scale_factor=scale_factor,
		min_limit=min_limit,
	)

	content = await request.body()
	try:
		data = get_litematic_preview(content, rescale_request)
	except Exception as exc:
		raise HTTPException(status_code=400, detail=f"Preview failed: {exc}") from exc
	return JSONResponse(content=data)


@app.post("/rescale")
async def rescale(
	request: Request,
	dimension: str = Query(...),
	target_size: Optional[int] = Query(None),
	scale_factor: Optional[float] = Query(None),
	min_limit: Optional[int] = Query(None),
	x_filename: Optional[str] = Header(None, alias="X-Filename"),
):
	if not x_filename or not x_filename.endswith(".litematic"):
		raise HTTPException(status_code=400, detail="X-Filename header with .litematic is required.")

	if target_size is None and scale_factor is None:
		raise HTTPException(status_code=400, detail="Provide target_size or scale_factor.")

	rescale_request = RescaleRequest(
		dimension=dimension,
		target_size=target_size,
		scale_factor=scale_factor,
		min_limit=min_limit,
	)

	content = await request.body()
	try:
		output_bytes = rescale_litematic(content, rescale_request)
	except Exception as exc:
		raise HTTPException(status_code=400, detail=f"Rescale failed: {exc}") from exc

	output_name = x_filename.replace(".litematic", "_rescaled.litematic")
	return Response(
		content=output_bytes,
		media_type="application/octet-stream",
		headers={"Content-Disposition": f"attachment; filename={output_name}"},
	)


base_dir = Path(__file__).resolve().parent.parent
frontend_dir = base_dir / "frontend"
static_dir = frontend_dir / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def index():
	return FileResponse(frontend_dir / "index.html")
