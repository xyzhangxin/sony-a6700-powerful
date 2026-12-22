[简体中文](README.md) | [English](README.en.md) | **Español**

# PowerBox y Powerful6700

Proyecto personal de investigación sobre el firmware, el protocolo de mantenimiento USB y la base inalámbrica de complementos PowerBox para la Sony A6700. El proyecto no tiene relación con Sony.

[Descargar PowerBox Installer 1.0.7 (Recomendado · Última versión)](https://pb.susukele.com/) · [Consola Web Inalámbrica PowerBox](https://pb.susukele.com) · [Sitio de Powerful6700](https://6700.susukele.com) · [Guía completa de la aplicación](应用/README.es.md)

## PowerBox Installer 1.0.7 · Núcleo 1.0.24

Solo para **Sony ILCE-6700 con firmware 2.00**. Descarga el [instalador](https://pb.susukele.com/) para Windows 10/11 x64 o Mac con Apple Silicon y macOS 13 o posterior. Extrae el archivo antes de abrir la aplicación.

- Si desaparece el menú PowerBox o no hay conexión inalámbrica, conecta la cámara por USB en modo de almacenamiento masivo. Cuando el instalador reconozca una versión compatible de 1.0.22 o 1.0.23, selecciona la actualización en un clic. Se conservan los complementos y los ajustes.
- Si usas la versión 1.0.23 y la conexión funciona, también puedes actualizar el núcleo en la [consola web](https://pb.susukele.com/online/). Usa USB para la primera instalación o para migrar desde Powerful6700.
- Espera a que el instalador indique que puedes desconectar el cable. Tras el reinicio, revisa la versión y los complementos en Ajustes → PowerBox. Si la recuperación pausa los complementos durante un arranque, espera a que termine y reinicia la cámara normalmente.

La consola web permite importar LUT en formato `.cube`. El modo de desarrollador admite complementos firmados con una clave personal. Verifica la clave en la cámara antes del primer uso. Los complementos se actualizan por separado en el catálogo.

El [conversor experimental PBLook](研究/PBLook/) permite convertir uno o varios archivos sRGB `.cube` a `.pblook` v2 sin conexión. Consulta las [mediciones y pruebas con la α6700](研究/PBLook/RESEARCH.md) (en chino).

[Notas de la versión y código fuente](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.0.7)

## Powerful6700 (Aplicación clásica de escritorio por USB)

Powerful6700 inspecciona el estado de la cámara por USB y permite activar o restaurar funciones desde el escritorio (las versiones anteriores siguen disponibles en [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)). Quienes ya usan Powerful6700 pueden migrar directamente a PowerBox 1.0.7 en un clic.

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
