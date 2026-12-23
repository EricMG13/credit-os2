import AdminTabFrame from "../AdminTabFrame";

export default function SpendControlsTab() {
  return (
    <AdminTabFrame
      title="Spend and controls"
      description="Provider spend projections and cap editing are unavailable in this view."
    >
      <label className="flex min-h-8 w-fit items-center gap-2 text-small text-text-small-strong">
        <input type="checkbox" defaultChecked disabled />
        Hide USD
      </label>
    </AdminTabFrame>
  );
}
