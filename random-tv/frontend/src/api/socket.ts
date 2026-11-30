// Placeholder for future WebSocket-based schedule-change notifications.
// Today the player asks /api/channels/{id}/now periodically and when an episode ends;
// later this can push live updates so clients switch programs without polling.
export type ChannelEvent = { type: "schedule_changed" };

export function subscribeToChannel(_onEvent: (event: ChannelEvent) => void): () => void {
  // Not implemented yet. Returns a no-op unsubscribe.
  return () => {};
}
