# PowerBox para Sony α6700

[简体中文](../../README.md) · [English](README.en.md) · Español

**PowerBox es una plataforma de complementos de código abierto para la Sony α6700 con firmware 2.00.**

Para la primera instalación, conecta la cámara al ordenador por USB y abre el asistente de PowerBox. Después, conecta el móvil o el ordenador a la misma red Wi-Fi que la cámara. Desde el navegador puedes instalar complementos, actualizar el núcleo, importar LUT y cambiar el sonido del obturador.

**[Consola web](https://pb.susukele.com/) · [Descargar el asistente](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0) · [Crear complementos](../../skills/) · [Recuperación con Pico](../../pico/)**

[![Página de inicio de PowerBox con búsqueda de cámaras y comparación de LUT](../assets/powerbox/home-en.png)](../assets/powerbox/home-en.png)

- **PowerBox ya instalado** — [Abre la consola web](https://pb.susukele.com/) y actualiza el núcleo directamente.
- **Primera instalación, migración o fallo de conexión anterior** — [Descarga el asistente 1.1.0](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0) para Windows x64 o Mac con chip de Apple. Comprueba la compatibilidad antes de continuar.
- **Escritura interrumpida o salida del servicio sin confirmar** — Mantén la alimentación y la conexión. Evita repetir la escritura. Usa el formulario del asistente y conserva tus copias en privado.

## Mercados en línea

**[Mercado de funciones](https://pb.susukele.com/online/?tab=features)** · Consulta las versiones y los requisitos de instalación de nueve funciones.

[![Lista de funciones de PowerBox en inglés](../assets/powerbox/features-en.png)](../assets/powerbox/features-en.png)

**[Mercado de LUT](https://pb.susukele.com/online/?tab=looks)** · Compara muestras de 11 estilos o importa tu propia LUT.

[![Muestras de retratos, paisajes y estilos de película](../assets/powerbox/looks-en.png)](../assets/powerbox/looks-en.png)

## Menú de la cámara · PBC 1.1.2

Abre Ajustes → PowerBox → Gestión de funciones para consultar el estado y el modo de inicio de cada función. Las capturas muestran el menú en chino de una α6700.

<p align="center">
  <a href="../assets/powerbox/pbc-menu.png"><img src="../assets/powerbox/pbc-menu.png" alt="Menú PowerBox en la α6700" width="400"></a>
  <a href="../assets/powerbox/pbc-features.png"><img src="../assets/powerbox/pbc-features.png" alt="Lista de siete funciones con sus estados" width="400"></a>
</p>

## Desarrollo

[Arquitectura](../architecture.md) · [Compilación](../development.md) · [Asistente](../../installer/) · [Núcleo 1.1.2](../../core/) · [Nueve complementos](../../plugins/) · [Skills de desarrollo y verificación](../../skills/) · [Web](../../web/) · [Servicio en la nube](../../services/cloud/)

Antes de investigar el firmware, lee la [guía de copias y recuperación con Pico](../../pico/). La compilación genera módulos sin firmar para comparar localmente. Las credenciales oficiales de firma se custodian por separado.

Proyecto comunitario independiente de Sony. Consulta los [límites de uso](../safety.es.md), la [licencia](../../LICENSE) y los [avisos](../../NOTICE). [Aplicación anterior](../../legacy/powerful6700/) · [Incidencias](https://github.com/xyzhangxin/sony-a6700-powerful/issues)

## Colaboradores y agradecimientos

- [@zhuorantiancheng](https://github.com/zhuorantiancheng) corrigió los falsos avisos de incompatibilidad por cambios en las marcas de tiempo y mejoró la compatibilidad con Windows y las pruebas multiplataforma ([#7](https://github.com/xyzhangxin/sony-a6700-powerful/pull/7), [#8](https://github.com/xyzhangxin/sony-a6700-powerful/pull/8)).
- [@wanghm105](https://github.com/wanghm105) informó de un fallo de compatibilidad tras reiniciar la cámara y compartió su investigación sobre la codificación de sonidos de obturador personalizados ([#9](https://github.com/xyzhangxin/sony-a6700-powerful/issues/9)).
- [@Binceenigne](https://github.com/Binceenigne) compartió su investigación sobre PPLUT para fotografía ([#22](https://github.com/xyzhangxin/sony-a6700-powerful/pull/22)) y presentó dos propuestas aún en revisión sobre la restauración de imágenes con Pico ([#37](https://github.com/xyzhangxin/sony-a6700-powerful/pull/37)) y la corrección de dominantes de color en las LUT ([#48](https://github.com/xyzhangxin/sony-a6700-powerful/pull/48)).
- [@dentikit](https://github.com/dentikit) aportó las traducciones al inglés y al español del README y de las pautas de uso originales ([#28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28)).

Gracias a quienes probaron PowerBox en su cámara, informaron de problemas y explicaron cómo reproducirlos. Consulta los [avisos del proyecto](../../NOTICE) y los [créditos de terceros](../../legacy/powerful6700/THIRD_PARTY_NOTICES.md).

## Apoya el proyecto

Si PowerBox te resulta útil, puedes contribuir a los gastos de tokens de IA para el desarrollo y las pruebas con la cámara.

<p align="center">
  <a href="../assets/支持项目.png"><img src="../assets/支持项目.png" alt="Códigos QR para donaciones por WeChat Pay y Alipay" width="600"></a>
</p>
