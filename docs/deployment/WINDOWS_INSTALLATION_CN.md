# Windows å®‰è£… QuantLoom

æœ¬æŒ‡å—é€‚ç”¨äºŽ Windows 10/11 æœ¬æœºè‡ªç”¨æˆ–å±€åŸŸç½‘æµ‹è¯•ã€‚ç”Ÿäº§å…¬ç½‘éƒ¨ç½²å»ºè®®ä½¿ç”¨ Linux äº‘æœåŠ¡å™¨ã€‚

## 1. å‰ç½®æ¡ä»¶

- 64 ä½ Windows 10 22H2 æˆ– Windows 11ã€‚
- BIOS/UEFI å·²å¼€å¯è™šæ‹ŸåŒ–ã€‚
- å®‰è£… [Docker Desktop](https://www.docker.com/products/docker-desktop/)ï¼Œå¯ç”¨ WSL 2 åŽç«¯å’Œ Docker Compose v2ã€‚
- è‡³å°‘ 8 GB å†…å­˜ã€20 GB å¯ç”¨ç£ç›˜ï¼›åŒæ—¶è¿è¡Œå›žæµ‹ä¸Ž AI ä»»åŠ¡å»ºè®® 16 GB å†…å­˜ã€‚

åœ¨ PowerShell éªŒè¯ï¼š

```powershell
docker version
docker compose version
docker info
```

`docker info` å¤±è´¥é€šå¸¸è¡¨ç¤º Docker Desktop å°šæœªå¯åŠ¨ï¼Œè€Œä¸æ˜¯ QuantLoom æ•…éšœã€‚

## 2. ä¸€é”®å®‰è£…

ä»¥æ™®é€šç”¨æˆ·æ‰“å¼€ PowerShellï¼š

```powershell
irm https://raw.githubusercontent.com/ombhalodiya21/quantloom/main/install.ps1 | iex
```

å®‰è£…å™¨ä¼šè¯¢é—®ç®¡ç†å‘˜è´¦å·ã€å¯†ç ã€é‚®ç®±å’Œç«¯å£ã€‚é»˜è®¤ç›®å½•æ˜¯ `%USERPROFILE%\quantloom`ã€‚å¦‚éœ€æŒ‡å®šç›®å½•ï¼š

```powershell
$env:QUANTLOOM_INSTALL_DIR = "D:\QuantLoom"
irm https://raw.githubusercontent.com/ombhalodiya21/quantloom/main/install.ps1 | iex
```

ä¸è¦åœ¨å·²ç»æœ‰æ•°æ®çš„å®žä¾‹ä¸Šéšæ„æ›´æ¢å®‰è£…ç›®å½•ï¼Œå¦åˆ™ Docker Compose ä¼šæŠŠå®ƒè¯†åˆ«ä¸ºå¦ä¸€ä¸ªé¡¹ç›®ã€‚

## 3. éªŒè¯å®‰è£…

```powershell
Set-Location "$HOME\quantloom"
docker compose ps
docker compose logs --tail 100 backend
```

æµè§ˆå™¨æ‰“å¼€ï¼š

- Webï¼š`http://127.0.0.1:8888`
- ç§»åŠ¨ H5ï¼š`http://127.0.0.1:8889`
- å¥åº·æ£€æŸ¥ï¼š`http://127.0.0.1:5000/api/health`

æ‰€æœ‰æ ¸å¿ƒæœåŠ¡åº”å¤„äºŽ `running` æˆ– `healthy`ã€‚æ•°æ®åº“è¿ç§»ç¬¬ä¸€æ¬¡å¯åŠ¨å¯èƒ½éœ€è¦å‡ åˆ†é’Ÿã€‚

## 4. å‡çº§

å†æ¬¡æ‰§è¡ŒåŒä¸€å®‰è£…å‘½ä»¤å³å¯åŒæ­¥ Composeã€çŽ¯å¢ƒæ¨¡æ¿å’Œé•œåƒã€‚å®‰è£…å™¨ä¿ç•™å·²æœ‰é…ç½®ï¼Œå¹¶åœ¨éœ€è¦æ—¶å¤‡ä»½ `.env`ã€‚

ä¹Ÿå¯ä»¥åœ¨å®‰è£…ç›®å½•æ‰‹åŠ¨æ‰§è¡Œï¼š

```powershell
docker compose pull
docker compose up -d
docker compose ps
```

å‡çº§å‰å…ˆå¤‡ä»½æ•°æ®åº“ã€‚ä¸è¦ç”¨ `docker compose down -v`ï¼Œ`-v` ä¼šåˆ é™¤æ•°æ®å·ã€‚

## 5. åœæ­¢ã€å¯åŠ¨å’ŒæŸ¥çœ‹æ—¥å¿—

```powershell
docker compose stop
docker compose start
docker compose restart backend
docker compose logs -f --tail 200 backend
```

## 6. å±€åŸŸç½‘è®¿é—®

é»˜è®¤ç«¯å£åªç»‘å®šåˆ° `127.0.0.1`ï¼Œå…¶ä»–è®¾å¤‡æ— æ³•è®¿é—®ã€‚éœ€è¦å±€åŸŸç½‘è®¿é—®æ—¶ï¼Œåº”å…ˆç†è§£è®¿é—®é£Žé™©ï¼Œå†ä¿®æ”¹ `.env` ä¸­çš„å‰ç«¯ç»‘å®šå’Œ Windows é˜²ç«å¢™ã€‚ä¸è¦æŠŠæ•°æ®åº“ã€Redisã€Kafka æˆ–åŽç«¯è°ƒè¯•ç«¯å£å¼€æ”¾åˆ°å…¬ç½‘ã€‚

æ­£å¼å…¬ç½‘æœåŠ¡è¯·ä½¿ç”¨åŸŸåã€HTTPS å’Œåå‘ä»£ç†ï¼Œå‚ç…§[äº‘æœåŠ¡å™¨éƒ¨ç½²](CLOUD_DEPLOYMENT_CN.md)ã€‚

## 7. å¸¸è§ Windows é—®é¢˜

- WSL 2 æœªå®‰è£…ï¼šæ‰§è¡Œ `wsl --install` åŽé‡å¯ï¼Œå†å¯åŠ¨ Docker Desktopã€‚
- è™šæ‹ŸåŒ–æœªå¼€å¯ï¼šåœ¨ä»»åŠ¡ç®¡ç†å™¨â€œæ€§èƒ½ â†’ CPUâ€ç¡®è®¤â€œè™šæ‹ŸåŒ–ï¼šå·²å¯ç”¨â€ã€‚
- ç«¯å£å ç”¨ï¼šç”¨ `Get-NetTCPConnection -LocalPort 8888` æŸ¥æ‰¾è¿›ç¨‹ï¼Œæˆ–åœ¨å®‰è£…å™¨ä¸­é€‰æ‹©å…¶ä»–ç«¯å£ã€‚
- Docker å†…å­˜ä¸è¶³ï¼šåœ¨ Docker Desktop/WSL é…ç½®ä¸­å¢žåŠ å†…å­˜ï¼Œä¸è¦åªåå¤é‡å¯å®¹å™¨ã€‚
- PowerShell æ— æ³•ä¸‹è½½ï¼šæ£€æŸ¥ä»£ç†ã€TLS å’Œ GitHub Raw è®¿é—®ï¼›ä¸è¦ä»Žä¸å¯ä¿¡é•œåƒå¤åˆ¶å®‰è£…è„šæœ¬ã€‚

æ›´å¤šæ•…éšœè§[å®‰è£…æ•…éšœæŽ’æŸ¥](INSTALL_TROUBLESHOOTING_CN.md)ã€‚å®‰è£…æˆåŠŸåŽè¿›å…¥[éƒ¨ç½²åŽé¦–æ¬¡è®¾ç½®](../getting-started/POST_INSTALL_SETUP_CN.md)ã€‚

