FROM node:20-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN npm install -g npm@11.13.0 && \
    NODE_ENV=development npm install && \
    echo "=== install complete ===" && \
    echo "=== total packages: $(ls node_modules/ | wc -l)" && \
    echo "=== .bin entries: $(ls node_modules/.bin/ 2>&1 | wc -l)" && \
    echo "=== vite binary: $(ls node_modules/.bin/vite 2>&1)" && \
    echo "=== vite pkg.json: $(cat node_modules/vite/package.json | grep '"version"' 2>&1)"

COPY . .
ARG VITE_API_BASE_URL=http://localhost:5000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
