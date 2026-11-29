<?php
declare(strict_types=1);

// Set up ~/.desk-to-desk-relay/config.php outside the site's document root.
header('Content-Type: application/json');
header('Cache-Control: no-store');

function reply(int $status, array $body): void {
    http_response_code($status);
    echo json_encode($body, JSON_UNESCAPED_SLASHES);
    exit;
}

if (empty($_SERVER['HTTPS']) || $_SERVER['HTTPS'] === 'off' || $_SERVER['REQUEST_METHOD'] !== 'POST') {
    reply(405, ['ok' => false]);
}

$home = getenv('HOME') ?: dirname($_SERVER['DOCUMENT_ROOT'] ?? '');
$configFile = ($home ?: '') . '/.desk-to-desk-relay/config.php';
if (!$home || !is_readable($configFile)) {
    reply(503, ['ok' => false]);
}

$config = require $configFile;
$secret = $config['token'] ?? '';
$root = $config['storage'] ?? '';
if (!is_string($secret) || !preg_match('/\A[a-f0-9]{64}\z/', $secret)
    || !is_string($root) || !is_dir($root)) {
    reply(503, ['ok' => false]);
}

$raw = file_get_contents('php://input', false, null, 0, 4097);
if ($raw === false || strlen($raw) > 4096) {
    reply(413, ['ok' => false]);
}

$data = json_decode($raw, true, 8);
if (!is_array($data) || !isset($data['token']) || !is_string($data['token'])
    || !hash_equals($secret, $data['token'])) {
    reply(403, ['ok' => false]);
}

$kind = $data['kind'] ?? '';
$mailbox = $data['mailbox'] ?? '';
if (!in_array($kind, ['request', 'result'], true)
    || !is_string($mailbox) || !preg_match('/\A[a-f0-9]{64}\z/', $mailbox)) {
    reply(400, ['ok' => false]);
}

$file = $root . DIRECTORY_SEPARATOR . $mailbox . '.' . $kind;
if (!array_key_exists('message', $data)) {
    $previous = is_file($file) ? file_get_contents($file) : false;
    reply(200, ['ok' => true, 'message' => $previous === false ? null : json_decode($previous, true)]);
}

$message = $data['message'];
if (!is_array($message) || count($message) !== 2 || !isset($message['body'], $message['mac'])
    || !is_string($message['body']) || strlen($message['body']) > 1400
    || !is_string($message['mac']) || !preg_match('/\A[a-f0-9]{64}\z/', $message['mac'])) {
    reply(400, ['ok' => false]);
}

$temp = tempnam($root, '.new-');
if ($temp === false) {
    reply(503, ['ok' => false]);
}
umask(0077);
$encoded = json_encode($message);
if ($encoded === false || file_put_contents($temp, $encoded) !== strlen($encoded) || !rename($temp, $file)) {
    @unlink($temp);
    reply(503, ['ok' => false]);
}
reply(200, ['ok' => true]);
