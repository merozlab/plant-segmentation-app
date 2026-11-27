# Stage 1: Build Stage
FROM oven/bun:1 AS build

WORKDIR /app

# Copy manifest and lockfile
COPY package.json bun.lock ./

# Install dependencies (frozen lockfile for reproducible builds)
RUN bun install --frozen-lockfile

# Copy source code
COPY . .

# Build the application
RUN bun run build

# Stage 2: Production Stage
FROM nginx:latest

# Copy built files from the build stage to the production image
COPY --from=build /app/dist /usr/share/nginx/html

# Container startup command for the web server (nginx in this case)
CMD ["nginx", "-g", "daemon off;"]
