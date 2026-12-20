export function greet({ name, role }: { name: string; role: string }): string {
    return `${name}:${role}`;
}

export const arrowOuter = (x: number) => {
    const insideArrowOuter = (y: number) => y + 1;
    return insideArrowOuter(x);
};

export class Svc {
    private _val = 0;

    handler = (x: number): number => {
        if (x > 0) {
            return x + 1;
        }
        return 0;
    };

    get value(): number {
        return this._val;
    }

    set value(v: number) {
        this._val = v;
    }
}
