<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Sunat;

use Greenter\Model\Response\StatusCdrResult;

final class SunatDocumentStatusResult
{
    /** @var bool */
    private $success;

    /** @var string */
    private $status;

    /** @var string|null */
    private $cdrCode;

    /** @var string|null */
    private $cdrDescription;

    /** @var string[] */
    private $cdrNotes;

    /** @var string|null */
    private $cdrZip;

    /** @var string|null */
    private $errorCode;

    /** @var string|null */
    private $errorMessage;

    /**
     * @param string[] $cdrNotes
     */
    private function __construct(
        bool $success,
        string $status,
        ?string $cdrCode,
        ?string $cdrDescription,
        array $cdrNotes,
        ?string $cdrZip,
        ?string $errorCode,
        ?string $errorMessage
    ) {
        $this->success = $success;
        $this->status = $status;
        $this->cdrCode = $cdrCode;
        $this->cdrDescription = $cdrDescription;
        $this->cdrNotes = $cdrNotes;
        $this->cdrZip = $cdrZip;
        $this->errorCode = $errorCode;
        $this->errorMessage = $errorMessage;
    }

    public static function fromStatusCdrResult(StatusCdrResult $result): self
    {
        $cdr = $result->getCdrResponse();
        $error = $result->getError();

        $cdrCode = $cdr ? $cdr->getCode() : $result->getCode();
        $description = $cdr ? $cdr->getDescription() : $result->getMessage();
        $notes = $cdr ? ($cdr->getNotes() ?: []) : [];
        $cdrZip = $result->getCdrZip();
        $errorCode = $error ? $error->getCode() : null;
        $errorMessage = $error ? $error->getMessage() : null;

        $accepted = (string) $cdrCode === '0';
        $hasStatus = $cdrCode !== null && $cdrCode !== '';

        if ($accepted) {
            $status = 'accepted';
        } elseif ($errorCode !== null || ($hasStatus && !$result->isSuccess())) {
            $status = 'rejected';
        } else {
            $status = 'unknown';
        }

        return new self(
            $accepted || ($result->isSuccess() === true && $hasStatus),
            $status,
            $cdrCode,
            $description,
            $notes,
            $cdrZip,
            $errorCode,
            $errorMessage
        );
    }

    public function success(): bool
    {
        return $this->success;
    }

    public function status(): string
    {
        return $this->status;
    }

    public function cdrCode(): ?string
    {
        return $this->cdrCode;
    }

    public function cdrDescription(): ?string
    {
        return $this->cdrDescription;
    }

    /**
     * @return string[]
     */
    public function cdrNotes(): array
    {
        return $this->cdrNotes;
    }

    public function cdrZip(): ?string
    {
        return $this->cdrZip;
    }

    public function errorCode(): ?string
    {
        return $this->errorCode;
    }

    public function errorMessage(): ?string
    {
        return $this->errorMessage;
    }
}
