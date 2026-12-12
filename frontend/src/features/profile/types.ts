// Career profile (API-PRO-*) and resumes (API-RES-*), as the SPA reads them.

export interface Fact {
  id: string;
  provenance: string;
  confidence: string | null;
  verified: boolean;
}

export interface HeaderField {
  value: string | number | null;
  provenance: string;
  confidence: string | null;
  verified: boolean;
}

export interface CareerSkill extends Fact {
  skill_id: string | null;
  raw_name: string;
  category: string | null;
  tier: "primary" | "secondary";
  years: number | null;
  last_used_year: number | null;
}

export interface Experience extends Fact {
  employer_name: string | null;
  title: string | null;
  start_month: string | null;
  end_month: string | null;
  is_current: boolean | null;
  location: string | null;
}

export interface Education extends Fact {
  institution: string | null;
  degree: string | null;
  field: string | null;
  start_year: number | null;
  end_year: number | null;
}

export interface Certification extends Fact {
  name: string | null;
  issuer: string | null;
  issued_on: string | null;
}

export interface Project extends Fact {
  name: string | null;
  description: string | null;
  url: string | null;
}

export interface ProfileLink {
  label: string;
  url: string;
}

export interface CareerProfile {
  version: number;
  status: string;
  confirmed_at: string | null;
  source_resume_id: string | null;
  fields: Record<string, HeaderField>;
  links: ProfileLink[];
  skills: CareerSkill[];
  experience: Experience[];
  education: Education[];
  certifications: Certification[];
  projects: Project[];
}

export interface Resume {
  id: string;
  label: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  page_count: number | null;
  status: string;
  is_primary: boolean;
  has_file: boolean;
  created_at: string;
  extraction: { status?: string; counts?: Record<string, number>; warnings?: string[] } | null;
}

export interface ApplyResult {
  version: number;
  added: Record<string, string[]>;
  updated: Record<string, string[]>;
  kept: number;
  header: string[];
}
