# Linux ä¸Ž macOS å®‰è£… QuantLoom

æœ¬æŒ‡å—é€‚ç”¨äºŽ Linux å·¥ä½œç«™ã€Linux å•æœºæœåŠ¡å™¨å’Œ macOS æœ¬æœºä½“éªŒã€‚å…¬ç½‘ç”Ÿäº§çŽ¯å¢ƒè¿˜éœ€ç»§ç»­å®ŒæˆåŸŸåã€HTTPSã€å¤‡ä»½ä¸Žç›‘æŽ§é…ç½®ã€‚

## 1. å‰ç½®æ¡ä»¶

- Linux æŽ¨è Ubuntu 22.04/24.04 æˆ– Debian 12ï¼›macOS ä½¿ç”¨ä»å— Docker Desktop æ”¯æŒçš„ç‰ˆæœ¬ã€‚
- Docker Engine æˆ– Docker Desktopï¼Œä¸” `docker compose version` å¯ç”¨ã€‚
- æœ€ä½Ž 4 æ ¸ã€8 GB å†…å­˜ã€20 GB å¯ç”¨ç£ç›˜ï¼›ç”Ÿäº§çŽ¯å¢ƒå»ºè®® 8 æ ¸ã€16 GB å’Œ 50 GB ä»¥ä¸Šç£ç›˜ã€‚
- `curl` å’Œæ­£å¸¸çš„ GitHub/GHCR ç½‘ç»œè®¿é—®ã€‚

Linux å®‰è£… Dockerï¼š

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
newgrp docker
docker info
docker compose version
```

macOS è¯·å®‰è£… Docker Desktop å¹¶ç­‰å¾…çŠ¶æ€æ˜¾ç¤º Docker Engine æ­£åœ¨è¿è¡Œã€‚

## 2. ä¸€é”®å®‰è£…

```bash
curl -fsSL https://raw.githubusercontent.com/ombhalodiya21/quantloom/main/install.sh | bash
```

æŒ‡å®šå®‰è£…ç›®å½•ï¼š

```bash
curl -fsSL https://raw.githubusercontent.com/ombhalodiya21/quantloom/main/install.sh | bash -s -- /opt/quantloom
```

å†™å…¥ `/opt` æ—¶éœ€è¦ç¡®ä¿å½“å‰ç”¨æˆ·å¯¹ç›®å½•æœ‰æƒé™ã€‚ä¸è¦ç›´æŽ¥ç”¨ root è¿è¡Œæ•´å¥—æœåŠ¡æ¥è§„é¿æƒé™é—®é¢˜ã€‚

## 3. éªŒè¯å®‰è£…

```bash
cd ~/quantloom
docker compose ps
docker compose logs --tail 100 backend
curl -fsS http://127.0.0.1:5000/api/health
```

æµè§ˆå™¨æ‰“å¼€ `http://127.0.0.1:8888`ã€‚è¿œç¨‹æœåŠ¡å™¨ä¸Šä¸è¦å…ˆæŠŠ 8888 æš´éœ²åˆ°å…¬ç½‘ï¼›ä½¿ç”¨ SSH éš§é“ä¸´æ—¶æ£€æŸ¥ï¼Œæˆ–ç»§ç»­é…ç½® Nginx å’Œ HTTPSã€‚

```bash
ssh -L 8888:127.0.0.1:8888 user@server
```

## 4. å…¬ç½‘éƒ¨ç½²

å…¬ç½‘æœåŠ¡å™¨å¿…é¡»ç»§ç»­å®Œæˆ[äº‘æœåŠ¡å™¨éƒ¨ç½²](CLOUD_DEPLOYMENT_CN.md)ä¸­çš„åŸŸåã€Nginxã€HTTPSã€é˜²ç«å¢™å’Œå›ºå®šé•œåƒç‰ˆæœ¬æ­¥éª¤ã€‚ä»…å¼€æ”¾ `22`ã€`80`ã€`443`ï¼Œå†…éƒ¨æœåŠ¡ä¿æŒå›žçŽ¯æˆ– Docker ç§ç½‘ç»‘å®šã€‚

## 5. å‡çº§å’Œæ—¥å¸¸è¿ç»´

å†æ¬¡è¿è¡Œå®‰è£…å™¨ä¼šä¿ç•™çŽ°æœ‰é…ç½®å¹¶åŒæ­¥æ–°å¢žçŽ¯å¢ƒå­—æ®µã€‚å‡çº§å‰å…ˆå¤‡ä»½æ•°æ®åº“ï¼š

```bash
cd ~/quantloom
docker compose pull
docker compose up -d
docker compose ps
docker compose logs -f --tail 200 backend
```

åœæ­¢æœåŠ¡ä½†ä¿ç•™æ•°æ®ï¼š

```bash
docker compose stop
```

ä¸è¦ä½¿ç”¨ `docker compose down -v`ï¼Œé™¤éžå·²ç»ç¡®è®¤è¦æ°¸ä¹…åˆ é™¤æ•°æ®å·ã€‚

## 6. macOS æ³¨æ„äº‹é¡¹

- Docker Desktop å¿…é¡»ä¿æŒè¿è¡Œï¼›å…³é—­åº”ç”¨ä¼šåœæ­¢æ‰€æœ‰å®¹å™¨ã€‚
- Apple Silicon ä½¿ç”¨å¤šæž¶æž„é•œåƒã€‚è‹¥ç¬¬ä¸‰æ–¹é•œåƒä¸æ”¯æŒå½“å‰æž¶æž„ï¼Œå…ˆæ£€æŸ¥å…·ä½“å¤±è´¥æœåŠ¡ï¼Œä¸è¦å…¨å±€å¼ºåˆ¶ `linux/amd64`ã€‚
- macOS èƒ½æž„å»º iOS å®¢æˆ·ç«¯ï¼Œä½†æœåŠ¡ç«¯ä»å»ºè®®ç”¨ Docker è¿è¡Œï¼›iOS æ‰“åŒ…è§[ç§»åŠ¨ç«¯éƒ¨ç½²](MOBILE_CLIENT_DEPLOYMENT_CN.md)ã€‚

ä¸‹ä¸€æ­¥å®Œæˆ[éƒ¨ç½²åŽé¦–æ¬¡è®¾ç½®](../getting-started/POST_INSTALL_SETUP_CN.md)ã€‚é‡åˆ°é•œåƒã€æ•°æ®åº“æˆ–å¥åº·æ£€æŸ¥é—®é¢˜æ—¶æŸ¥çœ‹[å®‰è£…æ•…éšœæŽ’æŸ¥](INSTALL_TROUBLESHOOTING_CN.md)ã€‚

