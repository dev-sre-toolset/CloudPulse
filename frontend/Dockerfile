FROM node:20-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN NODE_ENV=development npm install

RUN echo "=== .bin contents:" && ls node_modules/.bin/ | head -20 && \
    echo "=== vite package.json bin field:" && \
    cat node_modules/vite/package.json | grep -A3 '"bin"' && \
    echo "=== vite package files:" && ls node_modules/vite/ && \
    echo "=== npm ls vite:" && npm ls vite 2>&1

COPY . .
ARG VITE_API_BASE_URL=http://localhost:5000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
