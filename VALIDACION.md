# Validación de firmas

El servidor comprueba la firma PAdES recién recibida antes de actualizar la solicitud.
Se exige cobertura del PDF completo, integridad, vigencia actual, uso de firma,
cadena de confianza y comprobación de revocación de la autoridad intermedia y del certificado personal.
Se conservan las firmas anteriores y se compara la representación de las páginas sin anotaciones
a una resolución de 842 píxeles en el lado largo. Esta comparación visual es complementaria.
Se coteja la identidad del titular con la cuenta activa mediante el identificador de sujeto del certificado.
No es una validación histórica con sello de tiempo.

Las autoridades FNMT admitidas se instalan en el directorio fnmt desde la
[publicación oficial](https://www.sede.fnmt.gob.es/descargas/certificados-raiz-de-la-fnmt).
Incluye Ciudadano y Sector Público y sus variantes G2. Al renovar las autoridades,
verifica el origen, actualiza los certificados y revisa ISSUERS en signature_validation.py.
Se necesita Poppler y salida HTTP a www.cert.fnmt.es para descargar listas públicas firmadas.
El servidor comprueba su firma y vigencia. Se almacenan en memoria un máximo de 15 minutos
por proceso sin sobrepasar su fecha de actualización. No se envían documentos a la FNMT.
Ante cortes de conexión, descargas incompletas o respuestas HTTP temporales
(408, 429, 500, 502, 503 y 504), se realizan hasta tres intentos por lista,
con pausas de 0,5 y 1 segundo. Los tiempos de espera de red son 6, 3 y 2 segundos.
Si la FNMT indica Retry-After, se interrumpe la operación sin insistir.
Si falta una lista válida, la firma queda pendiente. Los reintentos no vuelven
a invocar AutoFirma ni repiten la escritura del documento.
El aviso se muestra en la bandeja y el motivo se registra sin copiar el certificado en la auditoría.

Ejecuta `python -m unittest test_access test_signatures test_identity` para las pruebas con datos temporales.

## Vinculación de cuentas

El identificador de persona física del sujeto de la firma nueva (serialNumber, con prefijo
IDCES- o sin él) debe ser un DNI o NIE con letra de control correcta. Se compara mediante
HMAC-SHA256 con la referencia generada para la cuenta activa de la sesión. No se asigna
la identidad en el primer uso. Los nombres visibles y el correo declarado en el certificado
no bastan para firmar. Una renovación que conserve el identificador no requiere alta nueva.

En un equipo autorizado, usa la relación oficial de personal XLSX con hoja PERSONAL DEL CENTRO
y encabezados en la fila 5. El JSON opcional asocia nombres completos del listado con correos
institucionales comprobados. Revisa las excepciones con Dirección antes de importar.
Ejecuta desde el proyecto con el entorno virtual activo, indicando el recuento verificado.

```bash
python enroll_identities.py "$LISTADO" --correos-confirmados "$CORRECCIONES" --esperados "$TOTAL"
```

El directorio privado del usuario del servicio es ~/.config/portafirmas (0700).
Protege identity.key e identity.json con permisos 0600. En cada instalación usa su propia
clave y genera sus referencias con esa misma clave. Transfiere los dos archivos juntos
por un canal privado si se generan fuera del servidor. Excluye del repositorio las fuentes,
las claves, los identificadores y los resultados de la importación.
El registro no contiene documentos de identidad en claro. Los PDF firmados sí incluyen
el certificado de su titular. Las cuentas nuevas, ambiguas o con cambios en el nombre
o correo quedan pendientes hasta regenerar los vínculos. La aplicación bloquea la firma
si no encuentra una referencia. Las firmas anteriores se conservan.

## Excepción individual mientras se verifica la ficha

El archivo privado opcional `pending-holder.tag` en la carpeta de identidad contiene un
único identificador de cuenta calculado con `account_tag` y la clave de la instalación.
Solo se aplica a esa ficha activa si aún no tiene referencia. Se comprueban el certificado,
el formato del identificador y la coincidencia del nombre y apellido registrados con el
inicio de los campos personales correspondientes del certificado, por palabras completas.
Se permiten nombres adicionales y segundos apellidos. También se rechaza un identificador
vinculado a otra cuenta. Esta comprobación no distingue a todos los homónimos.
La auditoría distingue `pending_name` de `document_id`. La vinculación ordinaria tiene
prioridad en cuanto se importa. Retira el archivo al finalizar la excepción.
