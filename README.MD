# Litematica Rescaler

A web application to rescale Litematica schema files (.litematic) along specific dimensions while preserving structure and curves.

## Features

- **Stretched Resampling**: Resizes builds along X, Y, or Z axes using intelligent coordinate mapping.
- **Gap Filling**: Automatically detects and fills gaps in thin structures like curves and statues when scaling up or down to prevent a sieve effect.
- **Resizing Analysis Algorithm**: Analyzes block density and palette complexity to determine structure fragility.
- **Two-Tier Safety Limits**:
  - **Absolute Minimum Size**: Hard limit at 10% of original size.
  - **Recommended Recognizable Minimum**: Dynamic limit (20% to 40%) based on complexity score.
- **Visual Previews**: Generates top-down 2D silhouette projections of the original and previewed structures on an HTML5 canvas.
- **Auto-Sync Inputs**: Typing a target size automatically calculates the scale factor, and vice versa.
- **Modern Clean UI**: A full-width, professional light-themed interface.

## Tech Stack

- **Backend**: Python 3.11, FastAPI, nbtlib, numpy.
- **Frontend**: HTML5, vanilla JavaScript, Tailwind CSS.

## Getting Started

### Prerequisites

- Python 3.11

### Installation

1. Navigate to the project root directory.
2. Install the required Python packages:
   ```bash
   pip install -r backend/requirements.txt
   ```

### Running the Application

1. Start the FastAPI server using Uvicorn:
   ```bash
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
2. Open your web browser and visit `http://127.0.0.1:8000` to access the user interface.

## Project Structure

- `backend/`: Contains the FastAPI application and core engine logic.
  - `main.py`: API endpoints.
  - `core/engine.py`: Litematica parsing, bit-unpacking, and rescaling algorithms.
- `frontend/`: Contains the static web assets.
  - `index.html`: The user interface.
  - `static/app.js`: Frontend logic, preview rendering, and API communication.
