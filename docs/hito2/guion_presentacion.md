# AgroSense · Hito 2 — Guion de la presentación

Notas del orador de AgroSense_Hito2_presentacion.pptx (también dentro del PPTX). Láminas 1–18: ~18 minutos; 19–21: respaldo para preguntas.

## 01_portada

Tiempo sugerido: medio minuto. Hola, somos José Pablo Bernal y Vicente Zapata, y les presentamos el Hito 2 de AgroSense. En el Hito 1 definimos el problema y los servicios; hoy mostramos la arquitectura de detalle, la seguridad con IAM y los costos. Si se quedan con un solo número, que sea este: operar AgroSense en la nube cuesta cerca de dos dólares por predio al año.

---

## 02_feedback

Tiempo sugerido: un minuto. Partimos por el feedback del Hito 1, porque cada punto tiene respuesta en esta presentación. Verificamos que el problema es real con datos del INIA y de la Universidad de Chile, y cuantificamos la merma y el ahorro para un predio de 20 hectáreas. Medimos el peso de cada archivo: un lote pesa 3,2 KB. Comparamos S3 con cinco alternativas de conexión directa, aclaramos la relación entre predio, zona y sensores, y la capa de cómputo ya está implementada y probada en MiniStack.

---

## 03_problema

Tiempo sugerido: un minuto y medio. El primer comentario fue si el problema era real, y lo es. Según el INIA, menos del 10 % de los productores de uva de mesa usa sensores o estaciones meteorológicas. Un estudio de la Universidad de Chile publicado en Aqua-LAC midió que entre un 20 y un 50 % del agua de riego se podía ahorrar sin perder producción. Llevado a un predio de 20 hectáreas, el escenario conservador da unos 4.000 dólares al año solo en energía de bombeo. Contra eso, la nube cuesta unos 2 dólares al año por predio: el ahorro la supera más de mil veces.

---

## 04_predio_zonas

Tiempo sugerido: un minuto y medio. Aquí respondemos cómo se relacionan sensores y zonas. Un predio tiene un gateway y se divide en zonas de riego; en nuestro ejemplo, el predio PR-001 tiene 20 hectáreas y 10 zonas. Cada zona corresponde a una válvula y unas 2 hectáreas, y es la unidad de decisión: las alertas se emiten por zona, no por sensor. Cada zona tiene dos sensores para tener redundancia: si uno falla, la zona sigue medida. Para la helada y el calor usamos el peor sensor de la zona; para humedad y pH, el promedio. El gateway junta las lecturas y cada 15 minutos sube un lote de 3,2 KB, lo que suma cerca de 9 MB al mes por predio.

---

## 05_mapa_vistas

Tiempo sugerido: medio minuto. Ahora pasamos a la arquitectura, siguiendo el método de diagramas del curso: una vista por pregunta. Vamos de lo general al detalle, desde AgroSense como caja negra hasta la configuración de la Lambda, y cerramos con el recorrido de los datos. Todos los diagramas usan la misma leyenda: actores externos en blanco, servicios gestionados en celeste, nuestro código en verde, persistencia en morado, y las fallas en naranjo.

---

## 06_nivel0

Tiempo sugerido: medio minuto. En el nivel 0, AgroSense es una caja negra. De un lado están los gateways, uno por predio, que envían las lecturas de sus 20 sensores; del otro, el agrónomo y el encargado, que reciben alertas y tendencias. Esta vista responde qué problema resolvemos y para quién, sin hablar todavía de tecnología.

---

## 07_nivel1

Tiempo sugerido: un minuto. En el nivel 1 aparecen todos los actores externos y lo que intercambian. El gateway envía por HTTPS un CSV cada 15 minutos. El encargado de fundo consulta el estado y las alertas de su predio. El agrónomo asesor, que atiende unos 25 predios, consulta tendencias con SQL, y el analista que opera la plataforma ve solo datos anonimizados. Cada flecha dice protocolo y dato; la implementación todavía se omite a propósito.

---

## 08_nivel2_servicios

Tiempo sugerido: un minuto y medio. El nivel 2 abre la caja y muestra los servicios de AWS. Los colores siguen la leyenda del curso: en celeste los servicios gestionados, en verde nuestro código, en morado donde se guardan datos. Los flujos están numerados y bajo cada flecha va el protocolo; todo viaja con TLS. Arriba está el plano de control: el gateway llama a API Gateway por HTTPS con su token, la Lambda presign valida ese token contra el catálogo en DynamoDB y le devuelve una URL prefirmada. Al medio va la ruta de datos: el gateway sube el CSV a S3 raw, que es la capa C1; S3 avisa a SQS, la capa C2; la Lambda processor, capa C3, lee los mensajes en lotes de 10, guarda el estado y las alertas en DynamoDB, capa C4, y el historial comprimido en S3 curated, que se consulta con Glue y Athena en la capa C5. En naranjo está la ruta de falla, que veremos en detalle más adelante. El detalle de protocolo y autenticación de cada flujo está en la lámina de respaldo A1, la 19.

---

## 09_secuencia

Tiempo sugerido: un minuto. Este es el mismo nivel 2, pero en el tiempo: un lote de extremo a extremo. El gateway pide una URL con su token, la Lambda presign valida el token en el catálogo y le devuelve una URL de 300 segundos, y el gateway sube el CSV directo a S3, que le responde 200 OK. Ahí el gateway terminó. Todo lo que sigue es asíncrono: S3 avisa a SQS, la Lambda processor recibe hasta 10 mensajes, lee el CSV, consulta el catálogo, escribe lecturas y alertas en DynamoDB y el historial en S3 curated, y al final borra los mensajes de la cola. Por eso un problema en el procesamiento nunca hace esperar al campo.

---

## 10_nivel3_red

Tiempo sugerido: un minuto. El nivel 3 responde qué queda expuesto y qué exige identidad. Todo vive en una cuenta AWS, en us-east-1, sin VPC ni NAT Gateway, porque el control lo hace IAM en cada llamada y un NAT sería el mayor costo fijo. Hacia internet solo quedan dos puertas: API Gateway, que exige el token del gateway, y S3 raw, que solo acepta un PUT con URL firmada. Las Lambdas y la cola no se pueden invocar desde afuera. Los datos, en DynamoDB, S3 curated y Athena, solo se leen con un rol IAM; los usuarios entran con credenciales temporales de STS que llevan la etiqueta de su predio, y los buckets rechazan cualquier conexión sin TLS.

---

## 11_s3_vs_directo

Tiempo sugerido: un minuto. Nos preguntaron por qué usar S3 y no una conexión directa o IoT Core. El número decisivo es este: en un día de heladas, con 20 sensores leyendo cada minuto, un predio genera unas 28.800 invocaciones si cada lectura viaja sola, y solo 288 si se agrupan en lotes cada 5 minutos y se suben a S3. Son 100 veces menos invocaciones, mensajes y escrituras. Además, el dispositivo no guarda claves de AWS: recibe una URL que vence en 5 minutos. Y como el gateway guarda los datos mientras no hay señal, tolera los cortes típicos del campo y conservamos el CSV original para reprocesar. Si en el futuro se controlaran válvulas desde la nube, AWS IoT Core sería la evolución natural.

---

## 12_resiliencia

Tiempo sugerido: un minuto. El patrón de resiliencia es reintentos con cola de mensajes fallidos. Cada lote espera en SQS; si la Lambda falla, el mensaje vuelve a estar visible a los 180 segundos y se reintenta hasta tres veces. Al tercer fallo pasa a la DLQ, que lo guarda 14 días, y una alarma de CloudWatch nos avisa apenas hay un mensaje ahí. Cuando corregimos el error, hacemos redrive y el lote vuelve a la cola. Tres detalles evitan problemas: con respuesta parcial de lote solo se reintenta el archivo que falló, las claves derivadas del archivo de origen hacen que reprocesar no duplique datos, y con máximo 10 Lambdas en paralelo un pico no dispara el costo ni satura DynamoDB.

---

## 13_nivel4_lambda

Tiempo sugerido: un minuto. El nivel 4 es el equivalente a ver el interior de Kubernetes, pero en serverless: solo aquí aparecen lotes, memoria, timeout y concurrencia. La cola tiene una visibilidad de 180 segundos y tres intentos antes de la DLQ, que guarda 14 días y dispara una alarma. El event source mapping entrega lotes de hasta 10 mensajes con una ventana de 5 segundos y reporta fallas por mensaje. La función corre en Python 3.12 sobre arm64, con 256 MB, 30 segundos de timeout, su propio rol y como máximo 10 instancias en paralelo; el catálogo queda en caché entre invocaciones. La configuración va en variables de entorno, los logs se guardan 14 días y no usa VPC.

---

## 14_computo

Tiempo sugerido: un minuto. La capa de cómputo es una Lambda en Python 3.12, sobre arm64 y con 256 MB. Hace cuatro pasos: descarga el CSV desde S3 raw, valida cada fila y que el sensor pertenezca a la zona que dice el catálogo, evalúa los umbrales por zona y guarda el estado y las alertas en DynamoDB y el historial en S3. En MiniStack medimos entre 70 y 350 milisegundos por lote. Incluso en la ráfaga de reconexión, con 1.800 lotes llegando juntos, la cola se vacía en menos de un minuto.

---

## 15_datos

Tiempo sugerido: un minuto. El dato también cruza fronteras, y cada tipo vive en un lugar distinto. El lote CSV original queda en S3 raw: pasa a Glacier a los 30 días y se borra a los 400. SQS solo transporta un evento de un kilobyte y medio. La Lambda valida y limpia, y no hay datos personales: ni RUT ni contactos, solo identificadores de predio, zona y sensor. En DynamoDB queda la última lectura de cada sensor, con TTL de 30 días, y las alertas; en S3 curated, el historial comprimido y particionado de forma permanente. Todo va cifrado en tránsito y en reposo, y como guardamos el CSV original, siempre podemos reprocesar.

---

## 16_zero_trust

Tiempo sugerido: un minuto y medio. Para seguridad aplicamos Zero Trust y menor privilegio: cada actor tiene una política propia y ninguna usa comodines en las acciones. El gateway no tiene claves de AWS: solo sube un archivo con una URL de 5 minutos. La Lambda presign solo firma subidas en el prefijo raw y lee el token del catálogo. La Lambda processor solo consume su cola, lee raw, escribe en curated y en DynamoDB. El agrónomo solo ve su predio: la condición LeadingKeys compara la clave de partición de DynamoDB con la etiqueta predio_id de su sesión, así que si intenta consultar otro predio, IAM lo rechaza. El encargado solo consulta las alertas de su predio, y el analista ve el historial anonimizado, con Deny explícito a DynamoDB y a los lotes crudos. En total son nueve políticas JSON en el repositorio: cinco de rol, una de confianza para Lambda y tres de recurso para los buckets y la cola. Ningún Allow usa comodines; los únicos asteriscos están en Deny, por ejemplo para rechazar conexiones sin TLS.

---

## 17_costos

Tiempo sugerido: un minuto y medio. Estimamos el costo para 25 predios con precios de lista de AWS en us-east-1. En carga normal son 2,65 dólares al mes, y en el pico, que es un mes completo de heladas con lecturas cada minuto y lotes cada 5 minutos, o sea el triple de lotes, 7,14 dólares. Una ráfaga de reconexión de 1.800 lotes no suma costo, porque se cobra por uso y no por velocidad. DynamoDB y S3 son los componentes más caros y explican cerca de tres cuartos del pico. Con el nivel gratuito de AWS bajaría a 1,98 y 5,78 dólares. Si suponemos 8 meses normales y 4 de heladas, sale cerca de 2 dólares por predio al año. Bajó desde los 10 dólares del Hito 1 porque ahora DynamoDB guarda solo la última lectura de cada sensor, y el historial vive en S3.

---

## 18_cierre

Tiempo sugerido: un minuto. Todo esto ya funciona: en MiniStack pasamos 13 de 13 pruebas, entre ellas la detección de una helada, el envío a la DLQ, un pico de 20 lotes, las consultas en Athena y la URL prefirmada con token válido y falso. En el Hito 3 vamos a escribir la infraestructura con Terraform modular, desplegarla en MiniStack y en AWS, y hacer la demo en vivo. Muchas gracias, ¿preguntas?

---

## 19_respaldo_flujos

Lámina de respaldo para preguntas. Todo el tráfico viaja con TLS y cada llamada se autentica. El gateway usa su token ante API Gateway y una URL prefirmada ante S3. Las Lambdas usan su propio rol con firma SigV4. La cola solo acepta eventos de nuestro bucket. El agrónomo consulta Athena con su workgroup y el encargado del predio consulta DynamoDB con credenciales limitadas a su predio. No usamos VPC propia, porque un NAT Gateway sería el mayor costo fijo sin agregar seguridad real: el control lo hace IAM en cada llamada.

---

## 20_respaldo_servicios

Lámina de respaldo para preguntas. Cada servicio reemplaza una alternativa más cara o más compleja. Elegimos API Gateway HTTP y no REST porque es más barato y nos basta. La Lambda presign evita guardar claves en el gateway. S3 da eventos nativos y conserva el original, a diferencia de una conexión directa. SQS con DLQ da reintentos que SNS o EventBridge no resuelven igual. Lambda cuesta cero en reposo, a diferencia de ECS o EC2. DynamoDB permite consultas por clave y control de acceso por fila, cosa que RDS o Timestream no dan tan simple. Y Athena consulta S3 con SQL sin servidores, en lugar de Redshift o EMR.

---

## 21_respaldo_escala

Lámina de respaldo para preguntas. El costo crece con los datos y no con el tiempo, porque no hay instancias ni cobros por hora. Con un predio son 55 centavos al mes en carga normal; con 500 predios, unos 44 dólares en carga normal y 134 en el pico. Desde 100 predios el pico se estabiliza en unos 27 centavos por predio al mes, porque las partes casi fijas, como el polling de SQS y las alarmas, se reparten entre más predios. Incluso con la tarifa anterior de DynamoDB, el pico de 25 predios subiría solo a unos 9,95 dólares al mes, así que la conclusión no cambia.
