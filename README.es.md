[简体中文](README.md) | [English](README.en.md) | **Español**

# PowerBox y Powerful6700

Proyecto personal de investigación sobre el firmware, el protocolo de mantenimiento USB y la base inalámbrica de complementos PowerBox para la Sony A6700. El proyecto no tiene relación con Sony.

[Descargar PowerBox Installer 1.0.5 (Recomendado · Última versión)](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [Consola Web Inalámbrica PowerBox](https://pb.susukele.com) · [Sitio de Powerful6700](https://6700.susukele.com) · [Guía completa de la aplicación](应用/README.es.md)

## PowerBox 1.0.5 (Recomendado · Actualizaciones y escritura inalámbricas)

**PowerBox Installer 1.0.5** (con **PowerBox Core 1.0.22** integrado) está disponible para Mac con Apple Silicon (macOS 13 o posterior) y Windows 10/11 x64. Solo es compatible con la **ILCE-6700 con firmware 2.00**.

Ejecuta PowerBox Installer una sola vez por USB para instalar la base mínima de 13 sectores (los usuarios de Powerful6700 pueden migrar en un clic). Tras la verificación, la cámara realiza un reinicio en frío seguro de forma automática; desconecta el cable USB y gestiona todas las funciones y actualizaciones sin cables desde el navegador en [pb.susukele.com](https://pb.susukele.com).

### Novedades y correcciones principales

- **Actualizaciones y escritura inalámbricas**: instala, activa, desinstala funciones y actualiza el núcleo PowerBox por Wi-Fi desde el navegador tras la instalación inicial por USB, con reinicio en frío en un clic y restauración automática del controlador de lectura SD (`USBSTOR`) en Windows.
- **Más LUTs integrados (LUTs personalizados próximamente)**: catálogo ampliado de presets de Aspecto Creativo con 10 ranuras, verificación de lectura y recarga en caliente sin reiniciar; **próximamente se abrirá la importación y edición de LUTs personalizados**.
- **Corrección de reinicios en FL23**: mayor estabilidad y autorrecuperación de FL2/FL3 tras reiniciar, además de instalación conjunta de FL2/FL3 y LUT en un mismo arranque con un solo reinicio en frío.
- **Mejora del menú de Cine EI**: corrección de la visualización del menú Cine EI / EI rápido, su estado de aislamiento y la consistencia al cambiar de modo, con funcionamiento independiente.
- **Corrección del sonido de obturador personalizado**: solucionados los fallos de activación del sonido de obturador personalizado como módulo independiente y conectadas las estadísticas globales de descargas/favoritos para sonidos y LUTs.

## Powerful6700 (Aplicación clásica de escritorio por USB)

Powerful6700 inspecciona el estado de la cámara por USB y permite activar o restaurar funciones desde el escritorio (las versiones anteriores siguen disponibles en [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)). Quienes ya usan Powerful6700 pueden migrar directamente a PowerBox 1.0.5 en un clic.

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
