import type { Metadata } from "next";

import { SignIn } from "@/components/sign-in";

export const metadata: Metadata = { title: "Sign in · Paideia" };

export default function SignInPage() {
  return <SignIn />;
}
