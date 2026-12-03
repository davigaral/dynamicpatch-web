import json
import sys
import traceback
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from osgeo import gdal

params = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out = Path(params["output_dir"])
out.mkdir(parents=True, exist_ok=True)

# Run the original package in a fresh process for every analysis.
from dynamicpatch import main

result = main.run_dynamicpatch(
    workpath=params["input"],
    year=params["years"],
    in_nodata=params["nodata"],
    connectivity=params["connectivity"],
    targ_pre=params["target"],
    study_area=None,
    map_show=params["map_show"],
    chart_show=params["chart_show"],
    unit=params["unit"],
    log_scale=params["log_scale"],
    export_map=False,
)

pattern, pattern_maps, map_title, generated_charts, chart_titles, outputs = result

# Use original input GeoTIFF as spatial reference for exported transition rasters.
src = gdal.Open(params["input"])
geo_transform = src.GetGeoTransform()
projection = src.GetProjection()
rows = src.RasterYSize
cols = src.RasterXSize
driver = gdal.GetDriverByName("GTiff")

manifest = {"maps": [], "charts": [], "summary_csv": None}

# Export one georeferenced transition raster per interval.
for i in range(pattern.shape[0]):
    filename = f"DynamicPATCH_{params['years'][i]}_{params['years'][i+1]}.tif"
    output = driver.Create(str(out / filename), cols, rows, 1, gdal.GDT_Int16, options=["COMPRESS=DEFLATE"])
    output.SetGeoTransform(geo_transform)
    output.SetProjection(projection)
    band = output.GetRasterBand(1)
    band.WriteArray(pattern[i].astype(np.int16))
    band.SetNoDataValue(-1)
    band.FlushCache()
    output.FlushCache()
    output = None
    manifest["maps"].append({
        "file": filename,
        "title": f"Procesos de transición: {params['years'][i]}–{params['years'][i+1]}"
    })

# Save charts returned by DynamicPATCH.
for i, fig in enumerate(generated_charts or []):
    filename = f"grafico_{i+1}.png"
    fig.savefig(out / filename, dpi=180, bbox_inches="tight")
    title = chart_titles[i] if chart_titles and i < len(chart_titles) else f"Gráfico {i+1}"
    manifest["charts"].append({"file": filename, "title": str(title)})

# Export gross-change table returned by the original package.
try:
    summary = outputs[0]
    if isinstance(summary, pd.DataFrame) and not summary.empty:
        summary_name = "cambios_brutos.csv"
        summary.to_csv(out / summary_name, index=False)
        manifest["summary_csv"] = summary_name
except Exception:
    pass

# Export a pixel-count summary for all DynamicPATCH transition codes.
code_names = {
    -1: "No Data",
    0: "Stable Absence",
    1: "Appearing",
    2: "Merging",
    3: "Filling",
    4: "Expanding",
    5: "Disappearing",
    6: "Splitting",
    7: "Perforating",
    8: "Contracting",
    9: "Stable Presence",
}
rows_summary = []
for i in range(pattern.shape[0]):
    values, counts = np.unique(pattern[i], return_counts=True)
    row = {"interval": f"{params['years'][i]}-{params['years'][i+1]}"}
    for value, count in zip(values, counts):
        row[code_names.get(int(value), f"Code {int(value)}")] = int(count)
    rows_summary.append(row)
pd.DataFrame(rows_summary).fillna(0).to_csv(out / "recuento_pixeles_por_proceso.csv", index=False)

(out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
