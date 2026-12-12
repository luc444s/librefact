# Servidor de pruebas para GRE

Servicio REST de pruebas (gratuito) de GRE Remisión y Transportista.  
Puedes usar este servicio de pruebas para las GRE, debido a que la Sunat NO dispone de ambiente de pruebas para las GRE.  
Se dispone de 3 servicios REST(autenticación, envío y consulta).

# **Para autenticación (POST):**

Consumir según [Manual de Autenticación GRE](https://cpe.sunat.gob.pe/sites/default/files/inline-files/Manual_Servicios_GRE.pdf) y reemplazar la URL de la Sunat por la siguiente URL de pruebas:

https\://gre-test.nubefact.com/v1/clientessol/\<client\_id\>/oauth2/token

Usar las siguientes credenciales para generar el token:

* client\_id \= test-85e5b0ae-255c-4891-a595-0b98c65c9854  
* client\_secret \= test-Hty/M6QshYvPgItX2P0+Kw==  
* username \= {numRucEmisor}MODDATOS  
* password \= MODDATOS

# **Para enviar GRE (POST):**

Enviar a esta ruta según la pestaña **PASO 1** del [Manual URL – GRE](https://cpe.sunat.gob.pe/sites/default/files/inline-files/ServicioREST_GRE-SEECont_v1.2_0.xlsx) y reemplazar la URL de la Sunat por la siguiente URL de pruebas:

https\://gre-test.nubefact.com/v1/contribuyente/gem/comprobantes/{numRucEmisor}-{codCpe}-{numSerie}-{numCpe}

# **Para consultar GRE (GET):**

Enviar a esta ruta según la pestaña **PASO 2** del [Manual URL – GRE](https://cpe.sunat.gob.pe/sites/default/files/inline-files/ServicioREST_GRE-SEECont_v1.2_0.xlsx) y reemplazar la URL de la Sunat por la siguiente URL de pruebas:

https\://gre-test.nubefact.com/v1/contribuyente/gem/comprobantes/envios/{numTicket}

**IMPORTANTE:** Este servicio de pruebas tiene las validaciones básicas de la SUNAT (XSD y algunas de XSL). El servicio de producción de la SUNAT tiene validaciones más estrictas.  
Revisar los manuales de la Sunat para consumir estos servicios.  
Guías y Manuales de elaboración – Sistemas del Contribuyente:

* [Manual de Servicios GRE (Actualizado 04/10/2022)](https://cpe.sunat.gob.pe/sites/default/files/inline-files/Manual_Servicios_GRE.pdf)  
* [Manual URL – GRE (Actualizado 25/10/2022)](https://cpe.sunat.gob.pe/sites/default/files/inline-files/ServicioREST_GRE-SEECont_v1.2_0.xlsx)  
* [Reglas de Validación publicado al 20/10/2022 (Nuevo)](https://cpe.sunat.gob.pe/sites/default/files/inline-files/ValidacionesGREv20221020_publicacion.xlsx)

Más información en:

* [https\://cpe.sunat.gob.pe/node/116](https://cpe.sunat.gob.pe/node/116)

