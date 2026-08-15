/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Allow Next.js to transpile workspace packages that ship TypeScript sources directly
  transpilePackages: ['@cozy-corner/api-contracts'],
};

export default nextConfig;
