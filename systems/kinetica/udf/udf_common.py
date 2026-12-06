"""UDF icinde kullanilan kucuk yardimcilar (kinetica_proc tablolari <-> numpy/pandas)."""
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


def write_df(proc_data, table, df):
    """DataFrame'i cikti tablosuna yazar (kolon adlari tabloyla ayni olmali)."""
    table.size = len(df)
    try:
        proc_data.from_df(df, table)
        return
    except Exception:
        pass
    for name in df.columns:
        out = table[name]
        vals = df[name].tolist()
        for i, v in enumerate(vals):
            out[i] = v


def seg_prefix(proc_data):
    info = proc_data.request_info
    return f"seg{info.get('data_segment_number', '0')}"
