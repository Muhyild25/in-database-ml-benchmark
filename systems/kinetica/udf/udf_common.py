"""UDF icinde kullanilan kucuk yardimcilar (kinetica_proc tablolari <-> numpy)."""
import numpy as np


def read_col(table, name, dtype):
    n = table.size
    c = table[name]
    try:
        arr = np.asarray(c[0:n], dtype=dtype)
        if arr.shape == (n,):
            return arr
    except Exception:
        pass
    return np.array([c[i] for i in range(n)], dtype=dtype)


def write_columns(table, columns):
    """{kolon: numpy dizisi} sozlugunu cikti tablosuna yazar (adlar tabloyla ayni olmali)."""
    table.size = len(next(iter(columns.values())))
    for name, values in columns.items():
        table[name][:] = values.tolist()


def seg_prefix(proc_data):
    info = proc_data.request_info
    return f"seg{info.get('data_segment_number', '0')}"
