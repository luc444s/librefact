# Compatibilidad Nubefact

Implementa las seis operaciones declaradas por las A.SPEC 0071/0072 en
`POST /api/v1/{integration_uuid}`. Se habilita únicamente después de ejecutar
la migración y configurar `NUBEFACT_TOKEN_PEPPER`. Los tokens se muestran una
sola vez y se almacenan con selector público y hash SHA-256 con pepper.
