# Multi-stage build: compile the Vite app, then serve static files via nginx.
# VITE_API_URL is a build-time arg because Vite inlines env vars at build.
# The browser runs on the host, so it must point at a host-reachable URL
# (default http://localhost:8000).
FROM node:20-alpine AS build
WORKDIR /app

ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=${VITE_API_URL}

COPY package.json ./
RUN npm install
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
CMD ["nginx", "-g", "daemon off;"]
