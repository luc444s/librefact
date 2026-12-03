<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

interface GreTokenStore
{
    /**
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     * @return array{token:string,expires_at:int,obtained_at:int}|null
     */
    public function read(array $identity): ?array;

    /**
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     * @param array{token:string,expires_at:int,obtained_at:int} $token
     */
    public function write(array $identity, array $token): void;

    /**
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     */
    public function delete(array $identity): void;

    public function deleteEnvironment(string $tenant, string $ruc, string $environment): void;

    public function deleteRuc(string $tenant, string $ruc): void;

    public function deleteRucEverywhere(string $ruc): void;

    /**
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     */
    public function lock(array $identity, int $timeoutMs): GreTokenLock;
}
