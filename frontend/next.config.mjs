/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
  async rewrites() {
    // On Vercel, root vercel.json routes /api/* directly to the FastAPI service.
    // Locally during `next dev`, proxy /api/* to the local FastAPI server when no external URL is set.
    if (
      process.env.NODE_ENV === "development" &&
      !process.env.VERCEL &&
      !process.env.NEXT_PUBLIC_API_URL
    ) {
      return [
        {
          source: "/api/:path*",
          destination: "http://127.0.0.1:8000/api/:path*",
        },
      ];
    }
    return [];
  },
};

export default nextConfig;
