# DynamicPATCH Web — Streamlit Community Cloud

Proyecto adaptado para desplegar la interfaz web de DynamicPATCH en Streamlit Community Cloud, sin Docker.

## Archivos
- `app.py`: interfaz Streamlit.
- `worker.py`: ejecución del paquete DynamicPATCH y exportación de resultados.
- `requirements.txt`: dependencias Python.
- `packages.txt`: dependencias Linux (GDAL y bibliotecas de sistema).
- `.streamlit/config.toml`: configuración de Streamlit.

## Despliegue
1. Sube el contenido de esta carpeta a la raíz de un repositorio GitHub.
2. En https://share.streamlit.io/ selecciona Create app.
3. Selecciona el repositorio, rama `main` y archivo `app.py`.
4. En Advanced settings, selecciona Python 3.11.
5. Pulsa Deploy.

## Aviso técnico
La instalación de GDAL depende de que la versión de `libgdal` disponible en el entorno de Community Cloud sea compatible con `GDAL==3.6.2`. Esta configuración es una primera propuesta de despliegue; si la compilación falla, consulta los logs de construcción y ajusta la versión de GDAL a la versión de `gdal-config` del sistema. No se ha podido validar una construcción completa en Community Cloud desde este entorno.

## Uso y limitaciones
- Sube dos o más GeoTIFF de una banda, uno por fecha.
- Los rásteres deben tener idénticas dimensiones, CRS y transformación espacial.
- Los códigos categóricos válidos deben estar entre 0 y 127; 255 se reserva para NoData.
- Se recomienda comenzar con rásteres pequeños y una sola ejecución simultánea. Community Cloud tiene límites de CPU y memoria; no se garantiza que procese rásteres grandes.
- Los archivos se envían al servidor de Streamlit. No subas datos sensibles o sujetos a restricciones sin revisar las condiciones de la plataforma.

## Referencia
Zhang, A., Pontius Jr, R. G., Bilintoh, T. M., Sangermano, F., & Rogan, J. (2025). DynamicPATCH: Method and software for spatially explicit dynamic patch transition characterization. *Landscape Ecology, 40*(7), 132. https://doi.org/10.1007/s10980-025-02120-1

Código original: https://github.com/zay1996/DynamicPATCH
