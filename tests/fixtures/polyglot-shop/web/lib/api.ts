export const API = process.env.NEXT_PUBLIC_API_URL;
export const getOrder = (id: string) => fetch(`${API}/orders/${id}`);
