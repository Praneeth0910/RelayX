export type CustomerChatMode = "mock" | "live";

export function getCustomerChatMode(value: string | undefined): CustomerChatMode {
  return value?.trim().toLowerCase() === "live" ? "live" : "mock";
}

export function isCustomerChatLiveMode(): boolean {
  return getCustomerChatMode(process.env.NEXT_PUBLIC_CUSTOMER_CHAT_MODE) === "live";
}
