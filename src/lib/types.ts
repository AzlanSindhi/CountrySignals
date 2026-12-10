export type CountPoint = { label: string; total: number };
export type CrimeData = {
  total: number;
  districts: number;
  categories: number;
  latestDate: string | null;
  monthly: CountPoint[];
  daily: CountPoint[];
  byDistrict: CountPoint[];
  byCrime: CountPoint[];
  byGroup: CountPoint[];
  portalUpdated: string | null;
  checkedAt: string;
};

export type Dimensions = { districts: string[]; crimes: string[] };
