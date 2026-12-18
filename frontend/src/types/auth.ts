export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  default_currency: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  email: string;
  full_name: string;
  password: string;
  default_currency?: string;
}
