const fileInput = document.getElementById("file-input");
const fileInfo = document.getElementById("file-info");
const form = document.getElementById("rescale-form");
const statusEl = document.getElementById("form-status");
const targetSizeInput = document.getElementById("target-size");
const scaleFactorInput = document.getElementById("scale-factor");
const minLimitInput = document.getElementById("min-limit");

let latestInfo = null;
const previewCache = new Map();
let previewDebounceTimer = null;
let isSyncing = false;

const setStatus = (message, isError = false) => {
  statusEl.textContent = message;
  statusEl.className = isError ? "text-sm text-red-500 font-medium" : "text-sm text-slate-600 font-medium";
};

const drawProjection = (canvasId, proj, width, height) => {
  const canvas = document.getElementById(canvasId);
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  
  ctx.fillStyle = "transparent";
  ctx.fillRect(0, 0, width, height);
  
  if (width === 0 || height === 0 || !proj || proj.length === 0) return;
  
  const imgData = ctx.createImageData(width, height);
  for (let i = 0; i < proj.length; i++) {
    const idx = i * 4;
    if (proj[i] === 1) {
      imgData.data[idx] = 51;     // R (slate-700)
      imgData.data[idx + 1] = 65; // G
      imgData.data[idx + 2] = 85; // B
      imgData.data[idx + 3] = 255;// A
    } else {
      imgData.data[idx + 3] = 0;  // Transparent
    }
  }
  ctx.putImageData(imgData, 0, 0);
  
  const scale = Math.min(300 / width, 300 / height);
  const visualW = Math.max(100, width * scale);
  canvas.style.width = `${visualW}px`;
};

const fetchPreview = async (dimension, target, file) => {
  const cacheKey = `${dimension}-${target}`;
  if (previewCache.has(cacheKey)) {
    return previewCache.get(cacheKey);
  }
  
  const backendUrl = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : "";
  const params = new URLSearchParams({ dimension, target_size: target });
  
  const response = await fetch(`${backendUrl}/preview?${params.toString()}`, {
    method: "POST",
    body: file,
    headers: {
      "X-Filename": file.name,
      "Content-Type": "application/octet-stream",
    },
  });
  
  if (!response.ok) throw new Error("Preview failed");
  const data = await response.json();
  previewCache.set(cacheKey, data);
  return data;
};

const renderInfo = (info) => {
  const formatDim = (dim) => `${dim.x} × ${dim.y} × ${dim.z}`;
  fileInfo.innerHTML = `
    <div class="mt-4 space-y-2 p-4 bg-slate-50 rounded-lg border border-slate-200">
      <div class="flex justify-between">
        <span class="text-slate-500">Original Size:</span>
        <span class="font-medium text-slate-900">${formatDim(info)}</span>
      </div>
      <div class="flex justify-between">
        <span class="text-slate-500">Total Blocks:</span>
        <span class="font-medium text-slate-900">${info.total_blocks.toLocaleString()} / ${info.volume.toLocaleString()} vol</span>
      </div>
      <div class="flex justify-between">
        <span class="text-slate-500">Absolute Minimum:</span>
        <span class="font-medium text-red-500">${formatDim(info.abs_min)}</span>
      </div>
      <div class="flex justify-between">
        <span class="text-slate-500">Recognizable Minimum:</span>
        <span class="font-medium text-yellow-600">${formatDim(info.rec_min)}</span>
      </div>
      <div class="flex justify-between border-t border-slate-200 pt-2 mt-2">
        <span class="text-slate-500">Distortion Risk:</span>
        <span id="distortion-risk" class="font-medium text-slate-400">Waiting for input...</span>
      </div>
    </div>
  `;
};

const updateDistortionRiskAndPreview = () => {
  if (!latestInfo) return;
  const dimension = form.elements["dimension"].value;
  const targetSize = parseFloat(targetSizeInput.value.trim());
  const scaleFactor = parseFloat(scaleFactorInput.value.trim());
  
  let target = 0;
  if (targetSize && !isNaN(targetSize)) {
    target = targetSize;
  } else if (scaleFactor && !isNaN(scaleFactor)) {
    target = Math.round(latestInfo[dimension] * scaleFactor);
  }
  
  const riskEl = document.getElementById("distortion-risk");
  const estimatedEl = document.getElementById("estimated-dimensions");
  
  if (target <= 0) {
    if (riskEl) {
      riskEl.textContent = "Waiting for input...";
      riskEl.className = "font-medium text-slate-400";
    }
    if (estimatedEl) {
      estimatedEl.textContent = "Waiting for input...";
    }
    return;
  }
  
  if (estimatedEl) {
    const scale = target / latestInfo[dimension];
    const ex = Math.max(1, Math.round(latestInfo.x * scale));
    const ey = Math.max(1, Math.round(latestInfo.y * scale));
    const ez = Math.max(1, Math.round(latestInfo.z * scale));
    estimatedEl.textContent = `${ex} × ${ey} × ${ez}`;
  }
  
  if (riskEl) {
    const absMin = latestInfo.abs_min[dimension];
    const recMin = latestInfo.rec_min[dimension];
    
    if (target < absMin) {
      riskEl.textContent = "Error: Below Absolute Minimum";
      riskEl.className = "font-bold text-red-600";
    } else if (target < recMin) {
      riskEl.textContent = "High (Structure may be unrecognizable)";
      riskEl.className = "font-bold text-red-500";
    } else if (target < recMin * 1.5) {
      riskEl.textContent = "Medium (Some detail loss)";
      riskEl.className = "font-bold text-yellow-500";
    } else {
      riskEl.textContent = "Low (Good preservation)";
      riskEl.className = "font-bold text-green-500";
    }
  }
  
  const file = fileInput.files[0];
  if (!file) return;
  
  clearTimeout(previewDebounceTimer);
  previewDebounceTimer = setTimeout(async () => {
    const statusEl = document.getElementById("preview-status");
    if (statusEl) statusEl.textContent = "(Processing...)";
    try {
      const data = await fetchPreview(dimension, target, file);
      drawProjection("canvas-preview", data.projection, data.proj_w, data.proj_h);
      if (statusEl) statusEl.textContent = "";
    } catch (e) {
      if (statusEl) statusEl.textContent = "(Failed)";
    }
  }, 500);
};

const onTargetSizeInput = () => {
  if (isSyncing || !latestInfo) return;
  const dimension = form.elements["dimension"].value;
  const original = latestInfo[dimension];
  const target = parseFloat(targetSizeInput.value.trim());
  
  isSyncing = true;
  if (!isNaN(target) && original > 0) {
    scaleFactorInput.value = (target / original).toFixed(4);
  } else if (targetSizeInput.value === "") {
    scaleFactorInput.value = "";
  }
  isSyncing = false;
  
  updateDistortionRiskAndPreview();
};

const onScaleFactorInput = () => {
  if (isSyncing || !latestInfo) return;
  const dimension = form.elements["dimension"].value;
  const original = latestInfo[dimension];
  const scale = parseFloat(scaleFactorInput.value.trim());
  
  isSyncing = true;
  if (!isNaN(scale)) {
    targetSizeInput.value = Math.round(original * scale);
  } else if (scaleFactorInput.value === "") {
    targetSizeInput.value = "";
  }
  isSyncing = false;
  
  updateDistortionRiskAndPreview();
};

const onDimensionChange = () => {
  if (targetSizeInput.value) {
    onTargetSizeInput();
  } else if (scaleFactorInput.value) {
    onScaleFactorInput();
  }
  updateDistortionRiskAndPreview();
};

targetSizeInput.addEventListener("input", onTargetSizeInput);
scaleFactorInput.addEventListener("input", onScaleFactorInput);
form.elements["dimension"].forEach(el => el.addEventListener("change", onDimensionChange));

fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) {
    fileInfo.textContent = "";
    return;
  }

  setStatus("Reading file info...");

  try {
    const backendUrl = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : "";
    const response = await fetch(`${backendUrl}/info`, {
      method: "POST",
      body: file,
      headers: {
        "X-Filename": file.name,
        "Content-Type": "application/octet-stream",
      },
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Failed to read file info");
    }

    latestInfo = await response.json();
    renderInfo(latestInfo);
    
    // Reset inputs
    isSyncing = true;
    targetSizeInput.value = "";
    scaleFactorInput.value = "";
    isSyncing = false;
    updateDistortionRiskAndPreview();
    
    drawProjection("canvas-original", latestInfo.projection, latestInfo.proj_w, latestInfo.proj_h);
    
    const previewCanvas = document.getElementById("canvas-preview");
    const pctx = previewCanvas.getContext("2d");
    pctx.clearRect(0, 0, previewCanvas.width, previewCanvas.height);
    
    setStatus("Ready to rescale.");
  } catch (error) {
    setStatus(error.message, true);
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const file = fileInput.files[0];
  if (!file) {
    setStatus("Please upload a .litematic file.", true);
    return;
  }

  const dimension = form.elements["dimension"].value;
  const targetSize = targetSizeInput.value.trim();
  const scaleFactor = scaleFactorInput.value.trim();
  const minLimit = minLimitInput.value.trim();

  if (!targetSize && !scaleFactor) {
    setStatus("Provide a target size or scale factor.", true);
    return;
  }

  let target = 0;
  if (targetSize) {
    target = parseFloat(targetSize);
  } else if (scaleFactor) {
    target = latestInfo[dimension] * parseFloat(scaleFactor);
  }

  if (target < latestInfo.abs_min[dimension]) {
    setStatus("Error: Target size is below the absolute minimum possible size.", true);
    return;
  }

  if (target < latestInfo.rec_min[dimension]) {
    const confirmed = window.confirm(
      "WARNING: The selected size is below the Recommended Recognizable Minimum.\n\n" +
      "Visual quality and shape preservation cannot be guaranteed at this size. The structure may become distorted or unreadable.\n\n" +
      "Do you want to proceed anyway?"
    );
    if (!confirmed) {
      setStatus("Rescale cancelled by user.");
      return;
    }
  }

  const params = new URLSearchParams({ dimension });
  if (targetSize) {
    params.set("target_size", targetSize);
  }
  if (scaleFactor) {
    params.set("scale_factor", scaleFactor);
  }
  if (minLimit) {
    params.set("min_limit", minLimit);
  }

  setStatus("Rescaling... this can take a while for large builds.");

  try {
    const backendUrl = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : "";
    const response = await fetch(`${backendUrl}/rescale?${params.toString()}`, {
      method: "POST",
      body: file,
      headers: {
        "X-Filename": file.name,
        "Content-Type": "application/octet-stream",
      },
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Rescale failed");
    }

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.name.replace(".litematic", "_rescaled.litematic");
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);

    setStatus("Rescale complete. Download started.");
  } catch (error) {
    setStatus(error.message, true);
  }
});
