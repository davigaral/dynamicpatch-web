import io
import re
import zipfile
import tempfile
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import streamlit as st
import matplotlib.pyplot as plt

st.set_page_config(page_title="DynamicPATCH Web", page_icon="🗺️", layout="wide")

st.title("DynamicPATCH Web")
st.caption("Análisis espacial de transiciones de fragmentos · Zhang et al. (2025)")

st.markdown(
    """
    Carga una serie temporal de mapas categóricos en GeoTIFF. La aplicación comprueba
    la compatibilidad espacial, ejecuta el paquete original **DynamicPATCH** y permite
    descargar los mapas y tablas de resultados.
    """
)

with st.sidebar:
    st.header("Parámetros del análisis")
    target = st.number_input(
        "Código de la categoría objetivo",
        min_value=0, max_value=127, value=1, step=1,
        help="Código que identifica la presencia de la categoría que se quiere analizar."
    )
    connectivity = st.radio(
        "Conectividad de los fragmentos",
        options=[8, 4],
        format_func=lambda x: "8 vecinos (Queen)" if x == 8 else "4 vecinos (Rook)",
        index=0
    )
    show_maps = st.checkbox("Generar mapas de transiciones", value=True)
    show_charts = st.checkbox("Generar gráficos", value=True)
    log_scale = st.checkbox("Escala logarítmica en distribución de tamaños", value=True)
    unit = st.selectbox(
        "Unidad de superficie de los gráficos",
        ["Automática", "Píxeles", "m²", "km²"],
        index=0
    )

st.subheader("1. Cargar mapas GeoTIFF")
uploads = st.file_uploader(
    "Selecciona dos o más rásteres GeoTIFF (una banda por fecha)",
    type=["tif", "tiff"],
    accept_multiple_files=True,
    help="Se ordenarán por el año de cuatro cifras incluido en el nombre. Si no existe, se utilizará el orden alfabético."
)

if not uploads or len(uploads) < 2:
    st.info("Necesitas cargar al menos dos GeoTIFF. Para una serie temporal, carga todos los mapas que quieras analizar.")
    st.stop()

def sort_key(upload):
    match = re.search(r"(19|20)\d{2}", upload.name)
    if match:
        return (0, int(match.group(0)), upload.name.lower())
    return (1, upload.name.lower(), upload.name.lower())

uploads = sorted(uploads, key=sort_key)

st.write("**Orden temporal detectado** (comprueba que sea correcto):")
st.dataframe(
    pd.DataFrame({
        "Orden": list(range(1, len(uploads) + 1)),
        "Archivo": [u.name for u in uploads]
    }),
    use_container_width=True,
    hide_index=True
)

default_years = []
for i, u in enumerate(uploads):
    m = re.search(r"(19|20)\d{2}", u.name)
    default_years.append(m.group(0) if m else str(i + 1))
years_text = st.text_input(
    "Años o etiquetas temporales, separados por comas",
    value=", ".join(default_years),
    help="Debe haber una etiqueta por GeoTIFF, en el mismo orden mostrado arriba. Se recomienda usar años numéricos."
)
year_parts = [x.strip() for x in years_text.split(",") if x.strip()]
if len(year_parts) != len(uploads):
    st.warning(f"Has indicado {len(year_parts)} etiquetas y has cargado {len(uploads)} mapas.")
    st.stop()
try:
    years = [int(x) for x in year_parts]
except ValueError:
    st.error("Introduce años numéricos (por ejemplo: 1990, 2000, 2010).")
    st.stop()
if len(set(years)) != len(years):
    st.error("Los años deben ser únicos.")
    st.stop()
if years != sorted(years):
    st.error("Las fechas deben estar en orden cronológico ascendente. Reordena los nombres de los archivos o las etiquetas.")
    st.stop()

st.subheader("2. Comprobación de los rásteres")
arrays = []
masks = []
profiles = []
errors = []
for upload in uploads:
    try:
        with rasterio.MemoryFile(upload.getvalue()) as mem:
            with mem.open() as ds:
                if ds.count != 1:
                    raise ValueError(f"tiene {ds.count} bandas; se requiere una banda por fecha.")
                arr = ds.read(1)
                mask = ds.read_masks(1) == 0
                if ds.nodata is not None:
                    mask |= arr == ds.nodata
                arrays.append(arr)
                masks.append(mask)
                profiles.append(ds.profile.copy())
    except Exception as exc:
        errors.append(f"{upload.name}: {exc}")

if errors:
    for e in errors:
        st.error(e)
    st.stop()

reference = profiles[0]
alignment_ok = True
for i, profile in enumerate(profiles[1:], start=2):
    checks = {
        "dimensiones": (profile["width"], profile["height"]) == (reference["width"], reference["height"]),
        "CRS": profile.get("crs") == reference.get("crs"),
        "transformación": profile.get("transform") == reference.get("transform"),
    }
    failed = [k for k, v in checks.items() if not v]
    if failed:
        alignment_ok = False
        st.error(f"{uploads[i-1].name}: no coincide en {', '.join(failed)}.")

if not alignment_ok:
    st.error(
        "Los rásteres deben compartir exactamente la misma cuadrícula. "
        "Reproyecta y recorta previamente en QGIS o ArcGIS Pro, utilizando vecino más próximo "
        "para conservar los códigos categóricos. Esta aplicación no remuestrea automáticamente."
    )
    st.stop()

st.success(
    f"{len(uploads)} rásteres alineados · {reference['width']:,} × {reference['height']:,} píxeles · "
    f"CRS: {reference.get('crs') or 'no definido'}"
)

# DynamicPATCH's current reader casts raster values to NumPy byte (signed int8).
# Use 255 as stored NoData, which becomes -1 after that cast.
nodata_stored = 255
nodata_dynamicpatch = -1
valid_masks = []
for arr, mask in zip(arrays, masks):
    if not np.issubdtype(arr.dtype, np.integer):
        if not np.all(np.isfinite(arr)) or not np.allclose(arr, np.rint(arr)):
            st.error("Los mapas deben contener códigos categóricos enteros, no variables continuas.")
            st.stop()
        arr = np.rint(arr).astype(np.int64)
    else:
        arr = arr.astype(np.int64, copy=False)
    if np.any((arr[~mask] < 0) | (arr[~mask] > 127)):
        st.error(
            "El paquete original convierte los valores a tipo byte con signo. "
            "Esta interfaz admite códigos de categoría entre 0 y 127. "
            "Recodifica previamente los valores en QGIS/ArcGIS."
        )
        st.stop()
    if np.any(arr[~mask] == nodata_stored):
        st.error("El valor 255 está reservado para NoData en esta interfaz. Recodifica esa categoría antes de continuar.")
        st.stop()
    valid_masks.append(mask)

# Use a common valid-data mask across all dates so the study area is consistent.
common_nodata = np.logical_or.reduce(valid_masks)
valid_count = int(np.count_nonzero(~common_nodata))
if valid_count == 0:
    st.error("No hay píxeles válidos comunes entre los mapas.")
    st.stop()
if not any(np.any((arr == int(target)) & ~mask) for arr, mask in zip(arrays, valid_masks)):
    st.warning("El código objetivo no aparece en ninguno de los mapas cargados.")

st.caption(
    f"Área común válida: {valid_count:,} píxeles. "
    "Las celdas NoData de cualquiera de las fechas se excluyen en todos los intervalos."
)

st.subheader("3. Ejecutar DynamicPATCH")
st.write(
    f"**Fechas:** {years[0]}–{years[-1]} · **Intervalos:** {len(years)-1} · "
    f"**Categoría objetivo:** {int(target)} · **Conectividad:** {connectivity}"
)

if st.button("▶ Ejecutar análisis", type="primary", use_container_width=True):
    with st.spinner("Ejecutando el paquete original DynamicPATCH…"):
        try:
            with tempfile.TemporaryDirectory(prefix="dynamicpatch_job_") as tmp_dir:
                tmp = Path(tmp_dir)
                input_tif = tmp / "serie_temporal.tif"
                output_dir = tmp / "resultados"
                output_dir.mkdir()

                # Write the temporal sequence as a multiband GeoTIFF.
                # DynamicPATCH's reader supports a single multiband .tif.
                out_profile = reference.copy()
                out_profile.update(
                    driver="GTiff",
                    count=len(arrays),
                    dtype="uint8",
                    nodata=nodata_stored,
                    compress="deflate",
                    BIGTIFF="IF_SAFER"
                )
                with rasterio.open(input_tif, "w", **out_profile) as dst:
                    for band_index, (arr, mask) in enumerate(zip(arrays, valid_masks), start=1):
                        data = np.asarray(arr, dtype=np.uint8).copy()
                        data[common_nodata] = nodata_stored
                        dst.write(data, band_index)
                        dst.set_band_description(band_index, str(years[band_index - 1]))

                params_path = tmp / "params.json"
                import json
                params = {
                    "input": str(input_tif),
                    "output_dir": str(output_dir),
                    "years": years,
                    "nodata": nodata_dynamicpatch,
                    "target": int(target),
                    "connectivity": int(connectivity),
                    "map_show": bool(show_maps),
                    "chart_show": bool(show_charts),
                    "log_scale": bool(log_scale),
                    "unit": {
                        "Automática": None,
                        "Píxeles": "pixels",
                        "m²": "sqm2",
                        "km²": "km2"
                    }[unit],
                    "profile": {
                        "width": reference["width"],
                        "height": reference["height"],
                        "crs": str(reference.get("crs")) if reference.get("crs") else None,
                        "transform": tuple(reference["transform"]),
                    }
                }
                params_path.write_text(json.dumps(params), encoding="utf-8")

                worker = Path(__file__).with_name("worker.py")
                proc = subprocess.run(
                    [sys.executable, str(worker), str(params_path)],
                    capture_output=True,
                    text=True,
                    timeout=3600
                )
                if proc.returncode != 0:
                    st.error("El motor DynamicPATCH no ha podido completar el análisis.")
                    st.code((proc.stderr or proc.stdout or "Sin detalles")[-10000:])
                    st.stop()

                manifest_path = output_dir / "manifest.json"
                if not manifest_path.exists():
                    st.error("El motor terminó, pero no se generó el manifiesto de resultados.")
                    st.code((proc.stdout or "Sin salida de consola.")[-7000:])
                    st.stop()
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

                st.success("Análisis completado.")
                if manifest.get("summary_csv"):
                    summary_path = output_dir / manifest["summary_csv"]
                    st.subheader("Cambios brutos")
                    st.dataframe(pd.read_csv(summary_path), use_container_width=True, hide_index=True)

                if manifest.get("maps"):
                    st.subheader("Mapas de procesos de transición")
                    for item in manifest["maps"]:
                        map_path = output_dir / item["file"]

                        with st.expander(item["title"], expanded=True):
                            # Read the original georeferenced transition raster.
                            with rasterio.open(map_path) as ds:
                                map_data = ds.read(1, masked=True)

                            # Display categorical values using a discrete colour map.
                            fig, ax = plt.subplots(figsize=(10, 7))
                            image = ax.imshow(
                                map_data,
                                cmap="tab10",
                                vmin=0,
                                vmax=9,
                                interpolation="nearest"
                            )

                            ax.set_title(item["title"])
                            ax.axis("off")

                            colorbar = fig.colorbar(
                                image,
                                ax=ax,
                                ticks=range(10),
                                fraction=0.035,
                                pad=0.02
                            )
                            colorbar.ax.set_yticklabels([
                                "0 - Stable Absence",
                                "1 - Appearing",
                                "2 - Merging",
                                "3 - Filling",
                                "4 - Expanding",
                                "5 - Disappearing",
                                "6 - Splitting",
                                "7 - Perforating",
                                "8 - Contracting",
                                "9 - Stable Presence"
                            ])

                            fig.tight_layout()
                            st.pyplot(fig, use_container_width=True)
                            plt.close(fig)

                            # Keep the original GeoTIFF available for download.
                            st.download_button(
                                f"Descargar {item['file']}",
                                data=map_path.read_bytes(),
                                file_name=item["file"],
                                mime="image/tiff",
                                key=f"dl_{item['file']}"
                            )

                if manifest.get("charts"):
                    st.subheader("Gráficos")
                    for item in manifest["charts"]:
                        st.image(str(output_dir / item["file"]), caption=item["title"], use_container_width=True)

                zip_buffer = io.BytesIO()
                with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                    for file in output_dir.rglob("*"):
                        if file.is_file():
                            zf.write(file, arcname=file.relative_to(output_dir))
                st.download_button(
                    "⬇ Descargar todos los resultados (ZIP)",
                    data=zip_buffer.getvalue(),
                    file_name="DynamicPATCH_resultados.zip",
                    mime="application/zip",
                    use_container_width=True
                )
                if proc.stdout.strip():
                    with st.expander("Registro de ejecución"):
                        st.text(proc.stdout[-6000:])
        except subprocess.TimeoutExpired:
            st.error("El análisis ha superado el límite de tiempo de una hora.")
        except Exception as exc:
            st.error(f"Error durante el análisis: {type(exc).__name__}: {exc}")

st.divider()
st.caption(
    "Motor de cálculo: DynamicPATCH (Zhang et al., 2025). "
    "Esta interfaz no modifica el algoritmo original."
)
st.caption(
    "Los GeoTIFF se envían al servidor para realizar el cálculo. "
    "La aplicación elimina los archivos temporales al finalizar la ejecución; "
    "no almacena una biblioteca permanente de los datos cargados."
)
