FROM node:22-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN NODE_OPTIONS="--max-old-space-size=512" NODE_ENV=development npm ci

COPY . .
ARG VITE_API_BASE_URL=http://localhost:5000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
