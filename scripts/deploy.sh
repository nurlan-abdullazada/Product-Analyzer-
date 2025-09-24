#!/bin/bash
# Production Deployment Script

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}🚀 Production Deployment Script${NC}"
echo "=================================="

# Check prerequisites
echo -e "${GREEN}[INFO]${NC} Prerequisites yoxlanılır..."

if ! command -v docker &> /dev/null; then
    echo -e "${RED}[ERROR]${NC} Docker quraşdırılmayıb!"
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo -e "${RED}[ERROR]${NC} Docker Compose quraşdırılmayıb!"
    exit 1
fi

if [ ! -f "config.env" ]; then
    echo -e "${RED}[ERROR]${NC} config.env faylı tapılmadı!"
    echo -e "${YELLOW}[WARNING]${NC} config.env.example faylını kopyalayıb düzənləyin"
    exit 1
fi

echo -e "${GREEN}[INFO]${NC} Prerequisites OK ✅"

# Create backup
BACKUP_DIR="./backups/$(date +%Y%m%d_%H%M%S)"
echo -e "${GREEN}[INFO]${NC} Backup yaradılır: $BACKUP_DIR"
mkdir -p "$BACKUP_DIR"

for dir in data logs; do
    if [ -d "$dir" ]; then
        cp -r "$dir" "$BACKUP_DIR/"
    fi
done

cp config.env "$BACKUP_DIR/" 2>/dev/null || true

# Stop existing services
echo -e "${GREEN}[INFO]${NC} Mövcud servislər dayandırılır..."
docker-compose -f docker-compose.prod.yml down --remove-orphans || true

# Pull latest images
echo -e "${GREEN}[INFO]${NC} Latest Docker images pull edilir..."
docker-compose -f docker-compose.prod.yml pull

# Start services
echo -e "${GREEN}[INFO]${NC} Yeni servislər başladılır..."
docker-compose -f docker-compose.prod.yml up -d

# Wait for services
echo -e "${GREEN}[INFO]${NC} Servislər hazırlanır..."
sleep 15

# Health check
echo -e "${GREEN}[INFO]${NC} Health check edilir..."
if curl -f -s http://localhost/health > /dev/null 2>&1; then
    echo -e "${GREEN}[INFO]${NC} Health check keçdi ✅"
else
    echo -e "${RED}[ERROR]${NC} Health check uğursuz oldu!"
    echo "Logları yoxlayın: docker-compose -f docker-compose.prod.yml logs"
    exit 1
fi

# Show status
echo -e "${GREEN}[INFO]${NC} Servis statusu:"
docker-compose -f docker-compose.prod.yml ps

echo ""
echo -e "${GREEN}🎉 Deployment uğurla tamamlandı!${NC}"
echo "=================================="
echo -e "Frontend: ${BLUE}http://localhost${NC}"
echo -e "Backup: ${BACKUP_DIR}"