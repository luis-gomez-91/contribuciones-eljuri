# Contribuciones · eljuri

Abre `index.html` con doble clic.

Antes de la primera vez: copia `personas.example.json` a `personas.json` con las personas y sus correos de git.

Para actualizar los datos: `./actualizar.sh` (necesita `git`, `python3` y `gh` con sesión iniciada).
La primera vez clona los repos en `.repos/`; después solo descarga lo nuevo.

Reglas (en `extraer.py`): rama principal, sin fusiones; cada persona suma todos sus correos;
un commit copiado entre repos cuenta una vez; repos excluidos en `EXCLUIDOS` (también en `actualizar.sh`).
Solo cuentan archivos de código escrito (se excluyen lockfiles, binarios, SDKs copiados, código generado,
carpetas de skills de IA, etc.; ver `NO_ES_CODIGO` en `extraer.py`). Un proyecto copiado a otro repo cuenta una vez.
"Código vivo" sale de `git blame` y se guarda en `.repos/.vivo-cache.json` para que actualizar sea rápido.
Las apps de VTEX se comparan con su original en github.com/vtex-apps (se descarga en `.repos/_vtex/`) y solo cuenta lo cambiado.
La explicación completa para quien mire la página está en el botón "ⓘ Cómo se cuenta".
