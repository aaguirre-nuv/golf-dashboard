import requests
from bs4 import BeautifulSoup

s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0", "Accept-Language": "es-ES,es;q=0.9"})

# Página de búsqueda
r = s.get("https://rfegolf.es/ClubPaginas/ClubSection.aspx", timeout=30)
with open("rfeg_seccion.html", "w", encoding="utf-8") as f:
    f.write(r.text)
print(f"Guardado rfeg_seccion.html ({len(r.text)} chars)")

# Página de un club concreto (La Herreria)
r2 = s.get("https://rfegolf.es/ClubPaginas/ClubMicrosite.aspx?ClubId=552", timeout=30)
with open("rfeg_herreria.html", "w", encoding="utf-8") as f:
    f.write(r2.text)
print(f"Guardado rfeg_herreria.html ({len(r2.text)} chars)")
