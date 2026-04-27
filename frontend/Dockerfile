FROM node:22-alpine AS builder

RUN corepack enable

WORKDIR /app
COPY package*.json ./
RUN pnpm import && pnpm install

COPY . .
RUN pnpm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
