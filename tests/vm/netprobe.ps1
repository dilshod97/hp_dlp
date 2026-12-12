foreach ($u in @("https://example.com", "https://api.telegram.org", "http://10.211.55.2:8050/health")) {
  try { $r = Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 6; "$u -> OCHIQ ($($r.StatusCode))" }
  catch { "$u -> YOPIQ" }
}
