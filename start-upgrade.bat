@echo off
cd /d "%~dp0"
echo Open http://localhost:8765/upgrade/ for the 3D Tiles version.
echo Original version remains at http://localhost:8765/
python -m http.server 8765 --bind 127.0.0.1 --directory dist
