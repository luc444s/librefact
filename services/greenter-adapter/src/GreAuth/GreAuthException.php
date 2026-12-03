<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

final class GreAuthException extends \RuntimeException
{
    private string $errorCode;

    public function __construct(string $errorCode, string $message = '', ?\Throwable $previous = null)
    {
        $this->errorCode = $errorCode;
        parent::__construct($message !== '' ? $message : $errorCode, 0, $previous);
    }

    public function errorCode(): string
    {
        return $this->errorCode;
    }
}
