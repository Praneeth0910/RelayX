import { ImageResponse } from "next/og";

export const relayxOgSize = { width: 1200, height: 630 };

export function createRelayxOgImage(pageTitle: string) {
  return new ImageResponse(
    (
      <div
        style={{
          display: "flex",
          width: "100%",
          height: "100%",
          padding: 48,
          backgroundColor: "#f3f6f3",
          backgroundImage:
            "radial-gradient(ellipse at 82% 16%, rgba(170, 213, 190, 0.28), transparent 43%)",
          fontFamily: "Arial, sans-serif",
        }}
      >
        <div
          style={{
            display: "flex",
            width: "100%",
            flexDirection: "column",
            justifyContent: "space-between",
            padding: 54,
            border: "1px solid #dce5de",
            borderRadius: 30,
            backgroundColor: "#ffffff",
            boxShadow: "0 18px 50px rgba(24, 39, 32, 0.07)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div
              style={{
                display: "flex",
                width: 48,
                height: 48,
                alignItems: "center",
                justifyContent: "center",
                borderRadius: 14,
                backgroundColor: "#173d2f",
                color: "#bce7d3",
                fontSize: 28,
                fontWeight: 700,
              }}
            >
              R
            </div>
            <div style={{ display: "flex", color: "#1b2922", fontSize: 28, fontWeight: 700 }}>
              relay<span style={{ color: "#3e9b76" }}>x</span>
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <div
              style={{
                display: "flex",
                color: "#617067",
                fontSize: 17,
                fontWeight: 700,
                letterSpacing: "0.13em",
              }}
            >
              DELIVERY RECOVERY WORKSPACE
            </div>
            <div
              style={{
                display: "flex",
                maxWidth: 920,
                color: "#17251e",
                fontSize: 62,
                fontWeight: 700,
                letterSpacing: "-0.04em",
                lineHeight: 1.08,
              }}
            >
              {pageTitle}
            </div>
            <div style={{ display: "flex", color: "#536158", fontSize: 24, fontWeight: 500 }}>
              Clear evidence. Accountable decisions.
            </div>
          </div>
          <div
            style={{
              display: "flex",
              alignSelf: "flex-start",
              padding: "10px 16px",
              border: "1px solid #dfe6e1",
              borderRadius: 999,
              backgroundColor: "#f7f9f7",
              color: "#536158",
              fontSize: 15,
              fontWeight: 700,
              letterSpacing: "0.08em",
            }}
          >
            LOCAL PREVIEW
          </div>
        </div>
      </div>
    ),
    relayxOgSize,
  );
}
