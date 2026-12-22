import http from 'k6/http';
import { check } from 'k6';
import { Rate } from 'k6/metrics';

const sli = new Rate('service_success');

export const options = {
    scenarios: {
        steady: {
            executor: 'constant-arrival-rate',
            rate: Number(__ENV.RATE || 50),
            timeUnit: '1s',
            duration: __ENV.DURATION || '6m',
            preAllocatedVUs: 200,
            maxVUs: 200,
        },
    },
};

export default function () {
    const res = http.get(
        `${__ENV.BASE_URL}/catalogue`,
        { timeout: '2s' }
    );

    const ok = check(res, {
        'Valid catalogue': (r) => {
            try {
                return r.status === 200 &&
                    Array.isArray(r.json()) &&
                    r.json().length > 0;
            } catch (_) {
                return false;
            }
        },
    });

    sli.add(ok);
}
