// Who is logged in. Kept in its own file so any screen can read it.
import { createContext, useContext } from "react";
import { User } from "./api";

export const AuthContext = createContext<{ user: User; logout: () => void }>(null as any);
export const useAuth = () => useContext(AuthContext);
