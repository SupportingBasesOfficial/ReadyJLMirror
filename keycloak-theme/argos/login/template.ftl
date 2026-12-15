<#macro registrationLayout bodyClass="" displayInfo=false displayMessage=true displayRequiredFields=false>
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Argos · JL Informática</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap">
  <link rel="stylesheet" href="${url.resourcesPath}/css/login.css"/>
</head>
<body>
  <div class="kc-page">

    <!-- LEFT PANEL -->
    <div class="kc-left">
      <div class="kc-left-logo">
        <svg viewBox="0 0 100 100" width="32" height="32" style="border-radius:8px;flex-shrink:0">
          <rect width="100" height="100" rx="22" fill="#1b3f82"/>
          <line x1="16" y1="24" x2="44" y2="24" stroke="white" stroke-width="8.5" stroke-linecap="round"/>
          <path d="M 35,24 L 35,66 Q 35,80 23,80 Q 11,80 11,67" stroke="white" stroke-width="8.5" stroke-linecap="round" fill="none"/>
          <polyline points="55,24 55,78 83,78" stroke="white" stroke-width="8.5" stroke-linecap="round" fill="none"/>
        </svg>
        <div>
          <span class="kc-left-brand">Argos</span>
          <span class="kc-left-sub">JL Informática</span>
        </div>
      </div>

      <div class="kc-left-hero">
        <h2>Visibilidade total.<br><em>Resposta</em> imediata.</h2>
        <p>Monitoramento centralizado para MSPs e equipes de TI que não podem se dar ao luxo de perder nada.</p>

        <div class="monitor-box">
          <div class="monitor-title">Status dos dispositivos — agora</div>
          <div class="device-row">
            <span class="status-dot dot-ok"></span>
            <span class="device-name">SRV-DC-01</span>
            <div class="device-bar"><div class="device-bar-fill bar-ok" style="width:94%"></div></div>
            <span class="device-pct">94%</span>
          </div>
          <div class="device-row">
            <span class="status-dot dot-ok"></span>
            <span class="device-name">FW-EDGE-02</span>
            <div class="device-bar"><div class="device-bar-fill bar-ok" style="width:88%"></div></div>
            <span class="device-pct">88%</span>
          </div>
          <div class="device-row">
            <span class="status-dot dot-warn"></span>
            <span class="device-name">SW-CORP-04</span>
            <div class="device-bar"><div class="device-bar-fill bar-warn" style="width:61%"></div></div>
            <span class="device-pct">61%</span>
          </div>
          <div class="device-row">
            <span class="status-dot dot-ok"></span>
            <span class="device-name">BKP-NAS-01</span>
            <div class="device-bar"><div class="device-bar-fill bar-ok" style="width:76%"></div></div>
            <span class="device-pct">76%</span>
          </div>
          <div class="heartbeat-row">
            <span class="hb-label">Latência</span>
            <svg class="hb-svg" height="28" viewBox="0 0 200 28" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path class="hb-path"
                d="M0,14 L30,14 L38,4 L46,24 L54,4 L62,24 L70,14 L90,14 L98,8 L106,20 L114,14 L200,14"
                stroke="#1BA898" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span class="hb-ms">12 ms</span>
          </div>
        </div>
      </div>

      <div class="kc-stats">
        <div class="stat">
          <div class="stat-n">4.2k+</div>
          <div class="stat-l">Dispositivos</div>
        </div>
        <div class="stat">
          <div class="stat-n">99.9%</div>
          <div class="stat-l">Uptime</div>
        </div>
        <div class="stat">
          <div class="stat-n">&lt;30s</div>
          <div class="stat-l">Detecção</div>
        </div>
      </div>
    </div>

    <!-- RIGHT PANEL -->
    <div class="kc-right">
      <div class="kc-card">
        <#nested "header">
        <#nested "form">
        <#if displayInfo><#nested "info"></#if>
      </div>
    </div>

  </div>
</body>
</html>
</#macro>
