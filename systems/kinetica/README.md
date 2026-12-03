# Kinetica

Owner: Hakan

- Kinetica Developer Edition on Docker, CPU mode
- Load only the columns the pipeline needs (memory limit: 16 GB RAM)
- Python UDFs (`create_proc` / `execute_proc`) running scikit-learn models inside the database

Constraints: in-memory, so data size is bounded by RAM; no GPU, so Kinetica's GPU acceleration is not measured; UDFs move data from the database process to Python, which adds time.
