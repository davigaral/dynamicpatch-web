#!/bin/bash
set -e

echo "Comprobando versión de GDAL del sistema..."
gdal-config --version

echo "Instalando GDAL Python con soporte NumPy..."
python -m pip install --no-cache-dir --no-build-isolation "GDAL[numpy]==$(gdal-config --version).*"

echo "Comprobando gdal_array..."
python -c "from osgeo import gdal_array; print('GDAL array OK')"
