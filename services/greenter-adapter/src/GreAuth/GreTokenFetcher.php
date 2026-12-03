<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

interface GreTokenFetcher
{
    /**
     * @return array{access_token:string,expires_in:int}
     */
    public function fetch(
        string $ruc,
        string $environment,
        string $clientId,
        string $clientSecret,
        string $solUser,
        string $solPassword
    ): array;
}
