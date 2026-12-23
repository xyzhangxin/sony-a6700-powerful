[简体中文](README.md) | [English](README.en.md) | **Español**

# PowerBox y Powerful6700

Proyecto personal de investigación sobre el firmware, el protocolo de mantenimiento USB y la base inalámbrica de complementos PowerBox para la Sony A6700. El proyecto no tiene relación con Sony.

[Descargar PowerBox Installer 1.1.0 (Recomendado · Última versión)](https://pb.susukele.com/) · [Consola Web Inalámbrica PowerBox](https://pb.susukele.com) · [Sitio de Powerful6700](https://6700.susukele.com) · [Guía completa de la aplicación](应用/README.es.md)

## PowerBox Installer 1.1.0 · Núcleo 1.1.2

Para **Sony ILCE-6700 con firmware 2.00**. Descarga la versión para Windows 10/11 x64 o macOS 13+ con Apple Silicon desde la [web](https://pb.susukele.com/) y descomprime el archivo completo.

- El asistente mejora la detección USB, la compatibilidad con el modo silencioso y la migración. Comprueba las actualizaciones firmadas. Si la escritura se interrumpe o no se confirma la salida del servicio, mantén la alimentación y la conexión. Envía un informe antes de volver a intentarlo.
- Los menús nativos de funciones y ajustes avanzados tienen siete filas. Sigue la guía de Wi-Fi y usa la conexión manual si no se detecta la cámara. Tras cargar la primera LUT, consulta la posición personalizada. Sigue las instrucciones en pantalla para el reinicio en frío.
- Copia las instrucciones para el agente en [Herramientas de desarrollo](https://pb.susukele.com/#plugin-kit) para crear y probar complementos en el ordenador. En modo de desarrollador importa solo complementos de confianza.

[Notas y código fuente](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0)

## Powerful6700 (Aplicación clásica de escritorio por USB)

Powerful6700 inspecciona el estado de la cámara por USB y permite activar o restaurar funciones desde el escritorio (las versiones anteriores siguen disponibles en [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)). Quienes ya usan Powerful6700 pueden migrar directamente a PowerBox 1.1.0 en un clic.

Modificar el firmware puede causar pérdida de datos o impedir que la cámara arranque, y puede afectar la garantía. Lee el [Aviso legal y límites de uso](声明与使用边界.es.md) antes de usar la herramienta. Extrae todo el archivo antes de abrir la aplicación. Una reinstalación confirmada de funciones anteriores borra las ranuras de sonidos personalizados y sus ajustes; conserva los archivos de audio originales.

| Carpeta | Contenido |
| --- | --- |
| [应用/powerbox-installer/](应用/powerbox-installer/) | Código fuente de PowerBox Installer (macOS / Windows) |
| [应用/services/cloud/](应用/services/cloud/) | Código del servicio cloud de sonidos de obturador, estadísticas de LUT y diagnóstico |
| [应用/](应用/) | Código fuente, pruebas y documentación de Powerful6700 |
| [Guía de cableado de Pico](硬件说明.md) | Lista de materiales, diagrama de cableado de VBUS y comprobaciones antes de conectar la alimentación (en chino) |
| [源码/](源码/) | Código de investigación independiente para Pico |
| [已验证文件/](已验证文件/) | Archivos fijos de arranque, referencias de código, hashes y licencias |

El código y la documentación propios usan GPL-3.0-only. Las licencias de terceros se describen en [LICENSE](LICENSE), [NOTICE](NOTICE) y los [avisos de la aplicación](应用/THIRD_PARTY_NOTICES.md). No subas firmware, copias de seguridad privadas, identificadores del dispositivo ni credenciales.

Basado en la traducción comunitaria de [@dentikit](https://github.com/dentikit) en el [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), adaptada a la estructura y versión actuales. Prevalece el [original en chino](README.md). La mayoría de la documentación técnica está en chino.
