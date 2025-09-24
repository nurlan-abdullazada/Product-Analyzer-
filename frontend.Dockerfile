FROM nginx:1.24-alpine

# Custom nginx config kopyala
COPY nginx.conf /etc/nginx/nginx.conf

# HTML faylını kopyala
COPY index.html /usr/share/nginx/html/

# Port
EXPOSE 8080

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --no-verbose --tries=1 --spider http://localhost:8080/ || exit 1

# nginx başlat
CMD ["nginx", "-g", "daemon off;"]