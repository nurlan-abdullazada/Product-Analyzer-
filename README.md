# 🔍 Product Analyzer - AI-Powered Product Research System
AI əsaslı məhsul araşdırma sistemi - CSV məhsul siyahısından avtomatik olaraq qiymət, şəkil, texniki xüsusiyyətlər və satış linklərini tapır.

## ✨ Xüsusiyyətlər

- 🤖 **AI-Powered Analysis**: Google Gemini + Regex fallback
- 🔍 **Multi-Source Search**: DuckDuckGo ilə çoxlu mənbə axtarışı
- 📊 **Intelligent Scoring**: Confidence əsaslı skorlama sistemi
- 📈 **CSV/Excel Export**: Nəticələri müxtəlif formatlarda yükləyin
- 🐳 **Docker Ready**: Tam containerized həll
- 🚀 **Production Ready**: Automated CI/CD ilə istehsala hazır
- 📱 **Responsive UI**: Modern və mobil-uyğun interfeys

## 🏗️ Arxitektura

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Frontend      │    │    Backend      │    │   External      │
│   (Nginx)       │────│   (Flask)       │────│   APIs          │
│   Port: 8080    │    │   Port: 5000    │    │   (DuckDuckGo,  │
└─────────────────┘    └─────────────────┘    │    Gemini)      │
                                              └─────────────────┘
```

## 🚀 Qurulum

### Docker ilə (Tövsiyə edilən)

1. **Repository klonlayın:**
```bash
git clone https://github.com/nurlan-abdullazada/Product-Analyzer-.git
cd Product-Analyzer-
```

2. **Konfiqurasiya faylını yaradın:**
```bash
cp config.env.example config.env
# config.env faylında GOOGLE_API_KEY dəyərini daxil edin
```

3. **Container-ləri başladın:**
```bash
docker-compose up --build -d
```

4. **Tətbiqi açın:**
- Frontend: http://localhost:8080
- Backend API: http://localhost:5000

### Production Deployment

```bash
# Production images istifadə edin
docker-compose -f docker-compose.prod.yml up -d

# Və ya deployment script
chmod +x scripts/deploy.sh
./scripts/deploy.sh
```

## 🔧 Konfiqurasiya

### Google API Key Əldə Etmək

1. [Google AI Studio](https://aistudio.google.com/app/apikey) saytına gedin
2. Yeni API key yaradın  
3. Key-i `config.env` faylında `GOOGLE_API_KEY` olaraq əlavə edin

### Environment Variables

| Dəyişən | Təsvir | Default |
|---------|--------|---------|
| `GOOGLE_API_KEY` | Gemini AI üçün API key | None |
| `FLASK_ENV` | Flask environment | production |
| `LOG_LEVEL` | Log səviyyəsi | INFO |
| `HTTP_TIMEOUT` | HTTP timeout (saniyə) | 30 |
| `MAX_WORKERS` | Worker sayı | 4 |

## 📋 İstifadə

### 1. CSV Hazırlamaq

CSV faylı aşağıdakı formatda olmalıdır:
```csv
SS,Material_Adi
1,Samsung Galaxy S23
2,iPhone 15 Pro Max
3,Logitech MX Master 3
```

Desteklənən sütun adları: `Material_Adi`, `Məhsul`, `Product`, `Name`

### 2. Analiz Prosesi

1. CSV faylını yükləyin
2. "Yüklə və Başlat" düyməsini basın
3. İrəliləyişi izləyin (real-time progress)
4. Nəticələri JSON/CSV formatında yükləyin

### 3. Nəticə Məlumatları

Hər məhsul üçün əldə edilən məlumat:
- 📝 **Attributes Name** - Məhsul adı və təsvir
- 🔧 **Attributes Value** - Texniki xüsusiyyətlər
- 🖼️ **Image of Material** - Məhsul şəkli
- 🛍️ **Link Where Item Can Be Bought** - Satış linki
- 💰 **Price** - Qiymət və valyuta
- 🏭 **Manufacturer Name** - İstehsalçı adı
- 🔢 **Part Number** - Model/Part nömrəsi
- 📊 **UNSPSC Code** - Beynəlxalq təsnifat kodu
- 🎯 **Confidence** - Dəqiqlik skorlaması (0-10)

## 🐳 Docker Commands

### Development
```bash
# Start services
docker-compose up --build -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down

# Restart specific service
docker-compose restart backend
```

### Production
```bash
# Deploy production
docker-compose -f docker-compose.prod.yml up -d

# Pull latest images
docker-compose -f docker-compose.prod.yml pull

# View production logs
docker-compose -f docker-compose.prod.yml logs -f

# Production deployment script
./scripts/deploy.sh
```

## 📊 API Documentation

### Endpoints

| Method | Endpoint | Təsvir |
|--------|----------|--------|
| GET | `/health` | Server health check |
| POST | `/upload` | CSV fayl yükləmə |
| GET | `/progress/<task_id>` | Task progress |
| GET | `/results/<task_id>` | Analiz nəticələri |
| GET | `/results/<task_id>.json` | JSON faylını yüklə |
| GET | `/results/<task_id>.csv` | CSV faylını yüklə |
| POST | `/cancel/<task_id>` | Task-ı dayandır |
| GET | `/stats` | Sistem statistikaları |

### API Response Nümunəsi

```json
{
  "data": [
    {
      "found_product_name": "Samsung Galaxy S23 128GB",
      "price": 1299.99,
      "currency": "USD",
      "image_url": "https://example.com/image.jpg",
      "purchase_link": "https://example.com/buy",
      "manufacturer_name": "Samsung",
      "confidence": 8.5,
      "source_domain": "samsung.com"
    }
  ],
  "meta": {
    "total_rows_in_csv": 100,
    "unique_names": 95,
    "processing_errors": 2
  }
}
```

## 🛠️ Development

### Local Development

```bash
# Virtual environment yaradın
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

# Dependencies yükləyin
pip install -r requirements.txt

# Backend başladın
python app.py

# Frontend serveri (yeni terminal)
python -m http.server 8080
```

### Code Style

```bash
# Code formatting (optional)
pip install black flake8
black app.py
flake8 app.py
```

## 🚦 Testing

### Manual Test

```bash
# API health check
curl http://localhost:5000/health

# Test CSV yüklə
curl -X POST -F "file=@test_data.csv" http://localhost:5000/upload

# Progress yoxla
curl http://localhost:5000/progress/TASK_ID
```

### Load Test

```bash
# Apache Bench ilə
ab -n 100 -c 10 http://localhost:5000/health
```

## 📈 Monitoring

### Container Status

```bash
# Container stats
docker stats

# Service status
docker-compose ps

# Health checks
curl http://localhost:5000/health
wget -q --spider http://localhost:8080/health
```

### Logs

```bash
# Backend logs
docker-compose logs backend -f

# All services
docker-compose logs -f

# System logs (if available)
tail -f logs/app.log
```

## 🛡️ Security

- 🔐 Non-root container users
- 🛡️ Security headers (nginx)
- 📝 Input validation və sanitization
- 🔑 API key şifrələməsi
- 🚫 CORS protection

## 🔧 Troubleshooting

### Common Issues

| Problem | Həll |
|---------|------|
| API əlçatan deyil | `docker-compose logs backend` |
| CORS xətası | Nginx proxy konfiqurasiyasını yoxla |
| Gemini API xətası | `config.env`-də API key yoxla |
| CSV oxunmur | UTF-8 formatında saxla |
| Container başlamır | `docker-compose down && docker-compose up -d` |

### Debug Commands

```bash
# Container içindən debug
docker exec -it product_analyzer_backend bash
tail -f /app/logs/app.log

# Network connectivity
docker network ls
docker network inspect product_analyzer_network

# Port conflicts
lsof -i :5000
lsof -i :8080
```

## 📚 Rate Limits

- **DuckDuckGo:** ~30 request/minute
- **Google Gemini:** 15 RPM (free tier)
- **Concurrent tasks:** 4 (konfiqurasiya ilə dəyişilə bilər)

## 🤝 Contributing

1. Repository fork edin
2. Feature branch yaradın (`git checkout -b feature/amazing-feature`)
3. Commit edin (`git commit -m 'Add amazing feature'`)
4. Push edin (`git push origin feature/amazing-feature`)
5. Pull Request açın

## 📄 License

Bu layihə MIT License altında yayımlanmışdır. Ətraflı məlumat üçün [LICENSE](LICENSE) faylına baxın.

## 🗺️ Roadmap

- [ ] Redis cache əlavə etmək
- [ ] Rate limiting təkmilləşdirmək  
- [ ] Çoxdilli dəstək
- [ ] Real-time WebSocket updates
- [ ] Machine learning model training
- [ ] Price tracking və alerts

## 📞 Support

- 📧 Issues: [GitHub Issues](https://github.com/nurlan-abdullazada/Product-Analyzer-/issues)
- 📚 Documentation: Bu README fayl

---

**Made with by [Nurlan Abdullazada](https://github.com/nurlan-abdullazada)**