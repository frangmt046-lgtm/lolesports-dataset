import os, sys
# Spark usa el python del .venv
os.environ["PYSPARK_PYTHON"] = sys.executable
os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

from pyspark.sql import SparkSession

spark = SparkSession.builder.master("local[*]").appName("prueba").getOrCreate()
df = spark.range(1_000_000).withColumnRenamed("id", "numero")
print("Filas: ", df.count())

df.write.mode("overwrite").parquet("prueba_parquet") #aqui se prueba winutils
print("Leido de vuelta: ", spark.read.parquet("prueba_parquet").count())
spark.stop()