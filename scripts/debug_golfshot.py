import requests
import urllib3
urllib3.disable_warnings()

r = requests.get(
    "https://play.golfshot.com/profiles/ElPZK/rounds",
    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    timeout=30,
    verify=False
)
print(f"Status: {r.status_code} | Tamaño: {len(r.text)} chars")

with open("golfshot_rounds.html", "w", encoding="utf-8") as f:
    f.write(r.text)
print("Guardado: golfshot_rounds.html")
