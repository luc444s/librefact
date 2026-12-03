# Riesgo de emisiones SUNAT ambiguas

## Advertencia

`retry_emission()` permite reenviar únicamente emisiones en estado `ERROR`.
Una excepción de red puede ocurrir después de que SUNAT haya recibido el
comprobante pero antes de que SYSTUTOR reciba o persista la respuesta. Reenviar
automáticamente en ese escenario podría repetir una operación cuyo resultado
real todavía es desconocido.

Los fallos demostrablemente previos al transporte quedan en `ERROR`. Los
timeouts, desconexiones, respuestas inválidas y respuestas HTTP ambiguas quedan
en `UNKNOWN`; no activan fallback CLI y no pueden reenviarse mediante retry.

## Condiciones previas para automatizar facturas y boletas

1. Mantener la separación entre errores previos al transporte y resultados
   ambiguos producidos durante o después del transporte. **Satisfecho.**
2. Consultar SUNAT por la identidad fiscal original antes de considerar un
   nuevo envío.
3. Prohibir el reenvío automático o manual mediante `retry_emission()` de
   documentos en estado `UNKNOWN`. **Satisfecho.**

Permanece abierto automatizar la conciliación con SUNAT por identidad fiscal.
Hasta entonces, las emisiones `UNKNOWN` requieren revisión o conciliación
manual y nunca deben cambiarse a `ERROR` solo para habilitar un reenvío.

## Invariante requerida

Un timeout, una desconexión o una respuesta no persistida no prueban que SUNAT
haya rechazado o ignorado el documento. Esos casos deben permanecer inciertos y
pasar por conciliación o revisión manual; nunca deben autorizar por sí solos un
reenvío automático.
