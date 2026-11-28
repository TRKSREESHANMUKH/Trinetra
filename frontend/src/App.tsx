import { Button } from "./components/common/Button";
import { Card } from "./components/common/Card";
import { Badge } from "./components/common/Badge";
import { RiskBadge } from "./components/common/RiskBadge";
import { StatusBadge } from "./components/common/StatusBadge";
import { Input } from "./components/common/Input";

function App() {
  return (
    <main className="min-h-screen bg-[#0b0f14] p-8 text-[#f3f6f8]">
      <div className="mx-auto max-w-4xl space-y-6">
        <div>
          <h1 className="text-3xl font-semibold">
            TRINETRA
          </h1>

          <p className="mt-2 text-[#9aa7b4]">
            Component System Test
          </p>
        </div>

        <Card className="p-6">
          <h2 className="mb-4 text-lg font-medium">
            Buttons
          </h2>

          <div className="flex flex-wrap gap-3">
            <Button>Primary</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger">Danger</Button>
          </div>
        </Card>

        <Card className="p-6">
          <h2 className="mb-4 text-lg font-medium">
            Badges
          </h2>

          <div className="flex flex-wrap gap-3">
            <Badge>Default</Badge>
            <Badge variant="success">Success</Badge>
            <Badge variant="warning">Warning</Badge>
            <Badge variant="danger">Danger</Badge>
          </div>
        </Card>

        <Card className="p-6">
          <h2 className="mb-4 text-lg font-medium">
            Risk
          </h2>

          <div className="flex flex-wrap gap-3">
            <RiskBadge risk="Low" />
            <RiskBadge risk="Moderate" />
            <RiskBadge risk="High" />
            <RiskBadge risk="Critical" />
          </div>
        </Card>

        <Card className="p-6">
          <h2 className="mb-4 text-lg font-medium">
            Status
          </h2>

          <div className="flex flex-wrap gap-3">
            <StatusBadge status="Active" />
            <StatusBadge status="Acknowledged" />
            <StatusBadge status="Investigating" />
            <StatusBadge status="Resolved" />
            <StatusBadge status="False Positive" />
          </div>
        </Card>

        <Card className="p-6">
          <h2 className="mb-4 text-lg font-medium">
            Input
          </h2>

          <Input placeholder="Search facilities, events..." />
        </Card>
      </div>
    </main>
  );
}

export default App;