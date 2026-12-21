<?php
// Lagado Ops: 「再開をお願いする」受付（合言葉チェック後に queue.json へ追記）
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');

const OPS_SALT = '82c6220d2cdebb6765c9fe10526fd61d';
const OPS_PASS_SHA256 = '26bd2089cdcc5e2dc1360c5f44ac8f6fc3a3c7ebff88643b303ed587f86b7995';
const OPS_ALLOWED = ['omikuji-ruby', 'omikuji-explanations', 'mishiranu-stations', 'mishiranu-readings', 'mishiranu-wave2'];
const OPS_QUEUE = __DIR__ . '/queue.json';
const OPS_COOLDOWN = 60;

function out($code, $body) {
    http_response_code($code);
    echo json_encode($body, JSON_UNESCAPED_UNICODE);
    exit;
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    out(405, ['ok' => false, 'error' => 'POST only']);
}

$job = $_POST['job'] ?? '';
$pass = $_POST['pass'] ?? '';

if (!in_array($job, OPS_ALLOWED, true)) {
    out(400, ['ok' => false, 'error' => 'unknown job']);
}

if (!hash_equals(OPS_PASS_SHA256, hash('sha256', OPS_SALT . $pass))) {
    usleep(800000);
    out(403, ['ok' => false, 'error' => 'passcode mismatch']);
}

$queue = [];
if (is_file(OPS_QUEUE)) {
    $decoded = json_decode((string) file_get_contents(OPS_QUEUE), true);
    if (is_array($decoded)) {
        $queue = $decoded;
    }
}

$now = time();
foreach (array_reverse($queue) as $q) {
    if (($q['job'] ?? '') === $job && ($now - (int) ($q['ts'] ?? 0)) < OPS_COOLDOWN) {
        out(200, ['ok' => true, 'job' => $job, 'note' => 'already requested just now']);
    }
}

$queue[] = ['job' => $job, 'ts' => $now, 'id' => bin2hex(random_bytes(6))];
$queue = array_slice($queue, -30);
file_put_contents(OPS_QUEUE, json_encode($queue, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT), LOCK_EX);

out(200, ['ok' => true, 'job' => $job, 'queued_at' => date('c', $now)]);
