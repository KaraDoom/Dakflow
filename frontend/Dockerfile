FROM node:22-slim AS build
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Where this web app finds the API. It is fixed when the image is built.
ENV API_URL=http://api:8000 NEXT_PUBLIC_DEMO=0 NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-slim
WORKDIR /srv
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000 API_URL=http://api:8000 NEXT_TELEMETRY_DISABLED=1
COPY --from=build /srv/.next/standalone ./
COPY --from=build /srv/.next/static ./.next/static
USER node
CMD ["node", "server.js"]
