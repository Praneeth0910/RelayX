import { ImageResponse } from "next/og";

export function createRelayXPreview(title: string, description: string): ImageResponse {
  return new ImageResponse(
    (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          width: "100%",
          height: "100%",
          padding: "58px 64px",
          background: "linear-gradient(135deg, #f3f5f1 0%, #f7faf7 56%, #edf5ef 100%)",
          color: "#17211e",
          fontFamily: "Arial, sans-serif",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div
            style={{
              display: "flex",
              width: 46,
              height: 46,
              alignItems: "center",
              justifyContent: "center",
              borderRadius: 13,
              border: "1px solid #c5e4dc",
              background: "#e5f3ef",
              color: "#0d766d",
              fontSize: 20,
              fontWeight: 800,
            }}
          >
            RX
          </div>
          <div style={{ display: "flex", alignItems: "baseline", fontSize: 29, fontWeight: 800, letterSpacing: -1.2 }}>
            <span>relay</span><span style={{ color: "#0d766d" }}>x</span>
          </div>
          <div
            style={{
              display: "flex",
              marginLeft: "auto",
              alignItems: "center",
              padding: "9px 13px",
              border: "1px solid #dfe7df",
              borderRadius: 999,
              background: "rgba(255,255,255,0.72)",
              color: "#526059",
              fontSize: 13,
              fontWeight: 700,
              letterSpacing: 1.1,
            }}
          >
            DELIVERY RECOVERY
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", marginTop: 76, maxWidth: 1000 }}>
          <div
            style={{
              display: "flex",
              color: "#5f6e65",
              fontSize: 15,
              fontWeight: 800,
              letterSpacing: 2.1,
            }}
          >
            RELAYX WORKSPACE
          </div>
          <div
            style={{
              display: "flex",
              marginTop: 17,
              color: "#17211e",
              fontSize: 64,
              fontWeight: 800,
              letterSpacing: -2.6,
              lineHeight: 1.08,
            }}
          >
            {title}
          </div>
          <div
            style={{
              display: "flex",
              marginTop: 20,
              maxWidth: 850,
              color: "#5f6e65",
              fontSize: 25,
              lineHeight: 1.45,
            }}
          >
            {description}
          </div>
        </div>

        <div style={{ display: "flex", gap: 15, marginTop: "auto" }}>
          {["Clear context", "Accountable actions", "Verified outcomes"].map((item) => (
            <div
              key={item}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "12px 16px",
                border: "1px solid #dfe7df",
                borderRadius: 11,
                background: "rgba(255,255,255,0.78)",
                color: "#526059",
                fontSize: 16,
                fontWeight: 650,
              }}
            >
              <div style={{ width: 8, height: 8, borderRadius: 20, background: "#0d766d" }} />
              {item}
            </div>
          ))}
        </div>
      </div>
    ),
    { width: 1200, height: 630 },
  );
}
