FROM node:20-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN NODE_ENV=development npm install

RUN echo "=== NODE_ENV: $NODE_ENV" && \
    echo "=== npm version: $(npm --version)" && \
    echo "=== node_modules exists: $(ls node_modules | wc -l) packages" && \
    echo "=== vite in node_modules: $(ls node_modules/.bin/vite 2>&1)" && \
    echo "=== vite dir exists: $(ls node_modules/vite 2>&1 | head -3)"

COPY . .
ARG VITE_API_BASE_URL=http://localhost:5000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
