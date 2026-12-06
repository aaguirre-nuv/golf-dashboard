Todos actualizados. El flujo ahora es:

Cuando caducan los tokens → abres secrets.json, pegas los nuevos valores de JWT/cookies, guardas. Los scripts los leen automáticamente.
Scripts que leen de secrets.json:

rfeg_download.py → JWT de RFEG
rfeg_games_detail.py → JWT de RFEG
golfshot_scraper.py → auth + sess de GolfShot


Scripts sin autenticación (no necesitan secrets):

rfeg_campos_scraper.py → web pública
rfeg_fedcodes.py → web pública
build_handicap_data.py → solo lee JSONs locales
build_unified.py → solo lee JSONs locales