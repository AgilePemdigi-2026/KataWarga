"""Penyamaran data pribadi sebelum teks ulasan dikirim ke API eksternal."""
import re

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_NIK = re.compile(r'(?<!\d)(?:\d[ .-]?){15}\d(?!\d)')  # 16 digit, boleh dipisah spasi/titik/strip
_NPWP = re.compile(r'(?<!\d)(?:\d[ .-]?){14}\d(?!\d)')  # 15 digit (termasuk format 12.345.678.9-012.345)
_TELEPON = re.compile(
    r'(?<!\d)(?:\(?(?:\+?62|0)\)?[ .-]?8\d|\(08\d{1,2}\))(?:[ .-]?\d){6,11}(?!\d)'
)


def samarkan_pii(teks):
    """Ganti email, NIK (16 digit), NPWP (15 digit), dan nomor telepon dengan penanda terstandar."""
    teks = str(teks or '')
    teks = _EMAIL.sub('[EMAIL]', teks)
    teks = _NIK.sub('[NIK]', teks)
    teks = _NPWP.sub('[NPWP]', teks)
    teks = _TELEPON.sub('[TELEPON]', teks)
    return teks
