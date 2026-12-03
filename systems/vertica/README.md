# Vertica

Owner: Cem

- Vertica Community Edition on Docker, with CPU and RAM limits matching Kinetica
- Load with `COPY`; tune projections (`ORDER BY`, `SEGMENTED BY`)
- Built-in SQL ML functions: `KMEANS`, `LINEAR_REG`, `RF_REGRESSOR`

Constraints: Community Edition allows up to 3 nodes and 1 TB; runs as a single node on one machine, so multi-node MPP scaling is not measured.
