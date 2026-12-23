[简体中文](README.md) | [English](README.en.md) | **Español**

# Powerful6700

Traducción comunitaria aportada por [@dentikit](https://github.com/dentikit) en el [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), actualizada para la versión 0.5.6. El [README en chino](README.md) y el [registro de validación](docs/VALIDATION.md) describen la implementación actual y los límites de las pruebas. La mayoría de los documentos enlazados están en chino.

Registro personal de aprendizaje sobre el firmware y el protocolo de mantenimiento USB de la Sony A6700, acompañado de la herramienta experimental **Powerful6700**. El proyecto no tiene relación con Sony.

Solo es compatible con la **ILCE-6700 con firmware 2.00**. Estas operaciones pueden afectar la garantía y conllevan riesgo de que la cámara no arranque y de pérdida de datos. Lee primero el [Aviso legal y límites de uso](docs/声明与使用边界.es.md).

La última versión publicada está en [GitHub Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest). **La versión actual es 0.5.6, disponible para macOS y Windows.**

Powerful6700 ofrece aplicaciones independientes para Mac con Apple Silicon y macOS 13 o posterior, y para Windows 11 x64. Ambas comparten el núcleo y los paquetes de funciones e incluyen su entorno de ejecución. No se ofrecen paquetes para Mac con Intel. Consulta las [notas de Windows](docs/WINDOWS.md).

Las funciones existentes incluyen FTP, la cortinilla del obturador al apagar, exposición flexible (con teclas personalizadas de vídeo), sonidos del obturador electrónico, menú en inglés nativo, FL2/FL3, nombres en chino para Creative Looks, diez ranuras de sonidos personalizados y Cine EI / Cine EI Quick (con tecla personalizada de cambio de Base ISO). El Mercado de sonidos permite preescucha, favoritos, importación de audio y recorte de forma de onda. Pixel Shift Multi Shooting y la estabilización Dynamic Active siguen desactivados. No se ofrece copia de seguridad ni recuperación completas de la cámara.

La versión 0.5.4 incorpora la selección nativa de inglés y las opciones completas de FTP para teclas personalizadas, mejoras de conexión y estado de operaciones en Windows y diagnósticos de fallos más completos. También introduce un índice firmado de actualizaciones con una fuente estática alternativa para reducir la dependencia de consultas anónimas a la API de GitHub. El [registro de cambios](CHANGELOG.md) distingue la implementación de la validación en cámara; esta lista no indica que las pruebas hayan terminado.

Para combinaciones anteriores compatibles, la aplicación solicita confirmación antes de desactivar la instalación anterior e instalar la versión nueva. **La reinstalación borra las ranuras de audio y los ajustes de sonidos personalizados. Conserva los archivos originales y vuelve a importarlos después.** Los usuarios nuevos instalan directamente. Un firmware o estado de instalación desconocido detiene la operación.

Antes de retirar el inglés nativo, cambia el idioma de la cámara a chino simplificado. Antes de retirar FTP, reasigna las teclas personalizadas que utilicen FTP. La aplicación comprueba los ajustes activos y guardados; no reintenta automáticamente una operación cuyo resultado no esté confirmado.

Las actualizaciones de la aplicación no instalan funciones en la cámara sin una acción aparte del usuario. Si un cliente antiguo queda bloqueado por el límite de consultas de GitHub, puede ser necesario descargar manualmente una versión nueva de la aplicación una vez.

Para desarrollar, consulta [Contribuir](CONTRIBUTING.md), la [arquitectura](docs/ARCHITECTURE.md) y el [registro de validación](docs/VALIDATION.md). El código y las pruebas están en `src/` y `tests/`. No subas firmware, copias privadas, identificadores de la cámara ni credenciales.

El código propio del proyecto se distribuye bajo **GPL-3.0-only**. Consulta [LICENSE](LICENSE), [NOTICE](NOTICE) y los [avisos de terceros](THIRD_PARTY_NOTICES.md).

Proyectos de referencia: [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE), [ILCE-7M4-RE](https://github.com/DavidBuchanan314/ILCE-7M4-RE) y [Arduino-Pico](https://github.com/earlephilhower/arduino-pico).

Gracias a [@zhuorantiancheng](https://github.com/zhuorantiancheng) por la corrección de compatibilidad del [PR #7](https://github.com/xyzhangxin/sony-a6700-powerful/pull/7), y a [@wanghm105](https://github.com/wanghm105) por el informe de una cámara real que ayudó a identificar el problema.
