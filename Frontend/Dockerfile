FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ENV VITE_API_URL=/
RUN npm run build && node scripts/compress-dist.mjs

FROM nginx:1.29-alpine AS runtime
COPY deploy/nginx.conf /etc/nginx/nginx.conf.template
COPY deploy/precompressed.conf /etc/nginx/precompressed.conf
COPY deploy/render-config.sh /docker-entrypoint.d/40-resq-config.sh
RUN chmod +x /docker-entrypoint.d/40-resq-config.sh
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]
